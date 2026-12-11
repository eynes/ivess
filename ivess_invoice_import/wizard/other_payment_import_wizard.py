import base64
import csv
import io
import logging
import re
import threading
import unicodedata
from datetime import date, datetime

import psycopg2

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.modules.registry import Registry
from odoo.service.server import cron_database_list

try:
    import openpyxl
    from openpyxl.utils.datetime import from_excel
except ImportError:  # pragma: no cover
    openpyxl = None
    from_excel = None

_logger = logging.getLogger(__name__)

# Encabezados esperados, en este orden (se comparan normalizados: sin
# acentos, en minúsculas y sin espacios de más).
EXPECTED_HEADERS = [
    "fecha",
    "diario",
    "ref pago",
    "empresa",
    "lineas del metodo de pago / metodo de pago",
    "lineas del metodo de pago / importe",
    "otros conceptos / descripcion",
    "otros conceptos / cuenta",
    "otros conceptos / importe",
]


class IvessOtherPaymentImportWizard(models.TransientModel):
    _name = "ivess.other.payment.import.wizard"
    _description = "Importador de otros pagos desde archivo Excel"

    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        default=lambda self: self.env.company,
        readonly=True,
        help="Compañía con la que se importa. El proceso en segundo plano no"
        " tiene compañía activa de navegador, por eso se guarda acá.",
    )
    file = fields.Binary(string="Archivo (.xlsx)", required=True)
    filename = fields.Char(string="Nombre de archivo")
    state = fields.Selection(
        [
            ("upload", "Subir archivo"),
            ("preview", "Previsualización"),
            ("processing", "Procesando"),
            ("interrupted", "Interrumpida"),
            ("done", "Resultado"),
        ],
        default="upload",
    )
    progress_total = fields.Integer(string="Pagos a procesar", readonly=True)
    progress_done = fields.Integer(string="Pagos procesados", readonly=True)
    last_heartbeat = fields.Datetime(
        string="Última señal de vida",
        readonly=True,
        help="Última vez que el proceso en segundo plano informó su avance.",
    )
    is_stalled = fields.Boolean(
        string="Sin señal de vida", compute="_compute_is_stalled"
    )
    process_error = fields.Text(string="Error del proceso", readonly=True)
    result_line_ids = fields.One2many(
        "ivess.other.payment.import.result.line",
        "wizard_id",
        string="Otros pagos",
    )
    total_count = fields.Integer(string="Total", readonly=True)
    ok_count = fields.Integer(string="OK", readonly=True)
    error_count = fields.Integer(string="Errores", readonly=True)

    # Segundos sin señal de vida a partir de los cuales una carga en curso
    # se considera cortada.
    _STALL_SECONDS = 300
    # Cada cuántos pagos procesados se informa el avance.
    _PROGRESS_EVERY = 25

    # ------------------------------------------------------------------
    # Paso 1 -> 2: leer archivo y validar (no crea pagos)
    # ------------------------------------------------------------------

    def action_preview(self):
        self.ensure_one()
        if not self.file:
            raise UserError(_("Adjuntá un archivo para importar."))
        if openpyxl is None:
            raise UserError(
                _(
                    "Falta la librería 'openpyxl' en el servidor para leer"
                    " archivos .xlsx."
                )
            )
        rows = self._read_excel_rows(base64.b64decode(self.file))
        cache = self._build_preview_cache(rows)

        self.result_line_ids.unlink()
        vals_list = [self._prepare_preview_line_vals(row, cache) for row in rows]
        if vals_list:
            self.env["ivess.other.payment.import.result.line"].create(vals_list)

        self.total_count = len(self.result_line_ids)
        self.error_count = len(self.result_line_ids.filtered("has_error"))
        self.ok_count = self.total_count - self.error_count
        self.state = "preview"
        return self._reopen()

    def action_back_to_upload(self):
        self.ensure_one()
        self.result_line_ids.unlink()
        self.state = "upload"
        return self._reopen()

    def action_export_errors(self):
        self.ensure_one()
        lines = self.result_line_ids.filtered("has_error")
        if not lines:
            raise UserError(_("No hay errores para exportar."))
        today = fields.Date.context_today(self)
        attachment = self.env["ir.attachment"].create(
            {
                "name": f"errores_import_otros_pagos_{today}.csv",
                "type": "binary",
                "datas": base64.b64encode(self._build_errors_csv(lines)),
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{attachment.id}?download=true",
            "target": "self",
        }

    def _build_errors_csv(self, lines):
        # ';' como delimitador y BOM utf-8 para que Excel (configuración
        # regional argentina) lo abra bien.
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(
            [
                _("Fila"),
                _("Fecha"),
                _("Ref Pago"),
                _("Método de pago"),
                _("Cuenta"),
                _("Importe"),
                _("Error"),
            ]
        )
        for line in lines:
            writer.writerow(
                [
                    line.row_number,
                    line.fecha or "",
                    line.referencia or "",
                    line.metodo_texto or "",
                    line.cuenta_texto or "",
                    line.importe_metodo,
                    (line.error_message or "").replace("\n", " | "),
                ]
            )
        return buffer.getvalue().encode("utf-8-sig")

    def _reopen(self):
        action = {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
        if self.state == "processing":
            # Vista liviana, sin la lista de pagos: la barra de progreso la
            # recarga cada pocos segundos.
            view = self.env.ref(
                "ivess_invoice_import.view_ivess_other_payment_import_wizard_progress"
            )
            action["views"] = [(view.id, "form")]
        return action

    def action_reopen(self):
        """Lo llama la barra de progreso cuando la carga terminó o se
        interrumpió, para volver a la vista completa."""
        self.ensure_one()
        if self.is_stalled:
            self.state = "interrupted"
        return self._reopen()

    # ------------------------------------------------------------------
    # Lectura y parseo del Excel
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_header(value):
        text = unicodedata.normalize("NFKD", str(value or ""))
        text = "".join(c for c in text if not unicodedata.combining(c))
        return re.sub(r"\s+", " ", text).strip().lower()

    @staticmethod
    def _norm_text(value):
        """Clave de comparación de textos: sin espacios de más ni mayúsculas."""
        return re.sub(r"\s+", " ", str(value or "")).strip().casefold()

    @staticmethod
    def _to_str(value):
        if value is None:
            return ""
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()

    @staticmethod
    def _to_float(value):
        """Devuelve el importe como float, o None si no es un número."""
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            return None
        if isinstance(value, int | float):
            return float(value)
        text = str(value).strip().replace("$", "").replace(" ", "")
        if "," in text:
            # Formato argentino: punto de miles y coma decimal.
            text = text.replace(".", "").replace(",", ".")
        try:
            return float(text)
        except ValueError:
            return None

    @staticmethod
    def _to_date(value):
        """Devuelve una fecha, o None si no se puede interpretar. Acepta fecha
        de Excel, número serial de Excel o texto dd/mm/aaaa / aaaa-mm-dd."""
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, int | float) and not isinstance(value, bool):
            try:
                return from_excel(value).date()
            except (ValueError, TypeError, OverflowError):
                return None
        text = str(value).strip()
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    def _read_excel_rows(self, content):
        try:
            workbook = openpyxl.load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception as exc:  # noqa: BLE001
            raise UserError(
                _("No se pudo leer el archivo. ¿Es un .xlsx válido? (%s)", exc)
            ) from exc
        sheet = workbook.worksheets[0]
        raw_rows = sheet.iter_rows(values_only=True)
        header = next(raw_rows, None)
        if header is None:
            raise UserError(_("El archivo está vacío."))
        headers = [self._normalize_header(h) for h in header[: len(EXPECTED_HEADERS)]]
        if headers != EXPECTED_HEADERS:
            raise UserError(
                _(
                    "Los encabezados del archivo no coinciden con el formato"
                    " esperado.\nEsperado: %(expected)s\nEncontrado: %(found)s",
                    expected=" | ".join(EXPECTED_HEADERS),
                    found=" | ".join(headers),
                )
            )
        rows = []
        for number, raw in enumerate(raw_rows, start=2):
            raw = list(raw[: len(EXPECTED_HEADERS)])
            raw += [None] * (len(EXPECTED_HEADERS) - len(raw))
            if not any(v not in (None, "") for v in raw):
                continue  # fila vacía
            rows.append(
                {
                    "row_number": number,
                    "fecha_raw": raw[0],
                    "diario": self._to_str(raw[1]),
                    "referencia": self._to_str(raw[2]),
                    "empresa": self._to_str(raw[3]),
                    "metodo": self._to_str(raw[4]),
                    "importe_metodo_raw": raw[5],
                    "concepto_descripcion": self._to_str(raw[6]),
                    "cuenta": self._to_str(raw[7]),
                    "importe_concepto_raw": raw[8],
                }
            )
        if not rows:
            raise UserError(_("El archivo no tiene filas para importar."))
        return rows

    # ------------------------------------------------------------------
    # Validación / previsualización
    # ------------------------------------------------------------------

    @staticmethod
    def _account_code(text):
        """Código de la cuenta: primer token de la celda (ej.
        '5.1.3.20.00 Gastos Varios' -> '5.1.3.20.00')."""
        parts = (text or "").split(None, 1)
        return parts[0] if parts else ""

    def _build_preview_cache(self, rows):
        """Resuelve de una sola vez, contra todas las filas, los lookups que
        de otro modo se repetirían con un search() por fila."""
        company = self.company_id or self.env.company
        env = self.env
        journals = env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "payment")]
        )
        journal_by_name = {}
        for journal in journals:
            journal_by_name.setdefault(self._norm_text(journal.name), []).append(
                journal
            )
        methods = env["ivess.other.payment.import.method"].search(
            [("company_id", "=", company.id)]
        )
        method_by_name = {self._norm_text(m.name): m.journal_id for m in methods}

        codes = {self._account_code(r["cuenta"]) for r in rows} - {""}
        accounts = (
            env["account.account"]
            .with_company(company)
            .search([("code", "in", list(codes))])
        )
        account_by_code = {}
        for account in accounts:
            account_by_code.setdefault(account.code, []).append(account)

        refs = {r["referencia"] for r in rows if r["referencia"]}
        existing = set()
        if refs:
            orders = env["account.payment.order"].search(
                [
                    ("company_id", "=", company.id),
                    ("other_payment", "=", True),
                    ("type", "=", "payment"),
                    ("reference", "in", list(refs)),
                ]
            )
            for order in orders:
                existing.add((order.reference, order.date, round(order.amount, 2)))
        return {
            "company": company,
            "journal_by_name": journal_by_name,
            "method_by_name": method_by_name,
            "account_by_code": account_by_code,
            "existing": existing,
            "seen": {},
        }

    def _check_amounts(self, row):
        """Devuelve (importe_metodo, importe_concepto, errores)."""
        errors = []
        importe_metodo = self._to_float(row["importe_metodo_raw"])
        importe_concepto = self._to_float(row["importe_concepto_raw"])
        for label, value in (
            (_("del método de pago"), importe_metodo),
            (_("del concepto"), importe_concepto),
        ):
            if value is None:
                errors.append(_("El importe %s no es un número.", label))
            elif value <= 0:
                errors.append(_("El importe %s debe ser mayor a cero.", label))
        if (
            importe_metodo is not None
            and importe_concepto is not None
            and round(importe_metodo, 2) != round(importe_concepto, 2)
        ):
            errors.append(
                _(
                    "El importe del método de pago (%(m)s) no coincide con el"
                    " del concepto (%(c)s).",
                    m=importe_metodo,
                    c=importe_concepto,
                )
            )
        return importe_metodo, importe_concepto, errors

    def _check_company(self, row, company):
        if not row["empresa"]:
            return [_("Falta la empresa.")]
        if self._norm_text(row["empresa"]) != self._norm_text(company.name):
            return [
                _(
                    "La empresa '%(file)s' no coincide con la compañía activa"
                    " '%(company)s'. Cambiá de compañía e importá de nuevo.",
                    file=row["empresa"],
                    company=company.name,
                )
            ]
        return []

    def _resolve_journal(self, row, cache):
        """Devuelve (diario, errores)."""
        journal = self.env["account.journal"]
        if not row["diario"]:
            return journal, [_("Falta el diario.")]
        found = cache["journal_by_name"].get(self._norm_text(row["diario"]), [])
        if not found:
            msg = _("No existe un diario de pagos llamado '%s'.", row["diario"])
            return journal, [msg]
        if len(found) > 1:
            msg = _("Hay más de un diario de pagos llamado '%s'.", row["diario"])
            return journal, [msg]
        return found[0], []

    def _resolve_method_journal(self, row, cache):
        """Devuelve (diario del método de pago, errores)."""
        empty = self.env["account.journal"]
        if not row["metodo"]:
            return empty, [_("Falta el método de pago.")]
        journal = cache["method_by_name"].get(self._norm_text(row["metodo"]), empty)
        if not journal:
            return empty, [
                _(
                    "El método de pago '%s' no está mapeado a un diario"
                    " (Contabilidad > Configuración > Métodos de pago"
                    " (importación de otros pagos)).",
                    row["metodo"],
                )
            ]
        return journal, []

    def _resolve_account(self, row, cache):
        """Devuelve (cuenta, errores)."""
        account = self.env["account.account"]
        code = self._account_code(row["cuenta"])
        if not code:
            return account, [_("Falta la cuenta del concepto.")]
        found = cache["account_by_code"].get(code, [])
        if not found:
            return account, [_("No existe la cuenta con código '%s'.", code)]
        if len(found) > 1:
            return account, [_("Hay más de una cuenta con código '%s'.", code)]
        return found[0], []

    def _check_duplicate(self, row, fecha, importe_metodo, cache, has_errors):
        if not (fecha and row["referencia"] and importe_metodo is not None):
            return []
        key = (row["referencia"], fecha, round(importe_metodo, 2))
        if key in cache["existing"]:
            return [
                _("El pago ya fue importado antes (misma fecha, Ref Pago e importe).")
            ]
        if key in cache["seen"]:
            return [
                _(
                    "Duplicado en el archivo: misma fecha, Ref Pago e importe"
                    " que la fila %s.",
                    cache["seen"][key],
                )
            ]
        if not has_errors:
            # Solo las filas válidas cuentan como "ya vistas": una fila con
            # otro error no debe marcar como duplicada a la correcta.
            cache["seen"][key] = row["row_number"]
        return []

    def _prepare_preview_line_vals(self, row, cache):
        fecha = self._to_date(row["fecha_raw"])
        errors = [] if fecha else [_("La fecha está vacía o no es válida.")]
        importe_metodo, importe_concepto, amount_errors = self._check_amounts(row)
        errors += amount_errors
        if not row["referencia"]:
            errors.append(_("Falta la Ref Pago."))
        errors += self._check_company(row, cache["company"])
        journal, journal_errors = self._resolve_journal(row, cache)
        method_journal, method_errors = self._resolve_method_journal(row, cache)
        account, account_errors = self._resolve_account(row, cache)
        errors += journal_errors + method_errors + account_errors
        errors += self._check_duplicate(
            row, fecha, importe_metodo, cache, has_errors=bool(errors)
        )
        return {
            "wizard_id": self.id,
            "row_number": row["row_number"],
            "fecha": fecha,
            "diario_texto": row["diario"],
            "referencia": row["referencia"],
            "empresa_texto": row["empresa"],
            "metodo_texto": row["metodo"],
            "importe_metodo": importe_metodo or 0.0,
            "concepto_descripcion": row["concepto_descripcion"],
            "cuenta_texto": row["cuenta"],
            "importe_concepto": importe_concepto or 0.0,
            "journal_id": journal.id,
            "method_journal_id": method_journal.id,
            "account_id": account.id,
            "has_error": bool(errors),
            "error_message": "\n".join(errors),
            "resultado": "error" if errors else "pending",
        }

    # ------------------------------------------------------------------
    # Paso 2 -> 3: confirmar y procesar en segundo plano
    # ------------------------------------------------------------------

    def _compute_is_stalled(self):
        now = fields.Datetime.now()
        for wizard in self:
            wizard.is_stalled = bool(
                wizard.state == "processing"
                and wizard.last_heartbeat
                and (now - wizard.last_heartbeat).total_seconds() > self._STALL_SECONDS
            )

    def action_confirm(self):
        """Deja la importación lista y la delega al cron: la petición no
        espera a que se creen los pagos, la pantalla muestra una barra de
        progreso y la carga no se cuelga."""
        self.ensure_one()
        if self.state != "preview":
            raise UserError(_("La importación ya fue confirmada."))
        pending = self.result_line_ids.filtered(lambda r: not r.has_error)
        if not pending:
            raise UserError(_("No hay filas sin errores para importar."))
        self.write(
            {
                "state": "processing",
                "progress_total": len(pending),
                "progress_done": 0,
                "last_heartbeat": fields.Datetime.now(),
                "process_error": False,
            }
        )
        # El cron lee el wizard desde otra transacción: debe estar guardado
        # antes de dispararlo.
        self.env.cr.commit()  # pylint: disable=invalid-commit
        self._launch_processing()
        return self._reopen()

    def _launch_processing(self):
        """Arranca el procesamiento en segundo plano: dispara el cron si
        atiende esta base; si no (base restaurada para pruebas con db_name
        fijo), procesa en un hilo del propio servidor."""
        self.ensure_one()
        dbname = self.env.cr.dbname
        if dbname in cron_database_list():
            self.env.ref("ivess_invoice_import.ir_cron_other_payment_import")._trigger()
            return
        threading.Thread(
            target=self._process_in_thread,
            args=(dbname, self.id),
            name=f"ivess-other-payment-import-{self.id}",
            daemon=True,
        ).start()

    @api.model
    def _process_in_thread(self, dbname, wizard_id):
        try:
            with Registry(dbname).cursor() as cr:
                env = api.Environment(cr, api.SUPERUSER_ID, {})
                env["ivess.other.payment.import.wizard"].browse(
                    wizard_id
                )._run_pending()
        except Exception:  # pylint: disable=broad-except # noqa: BLE001
            _logger.exception(
                "Importación de otros pagos %s: falló el proceso en segundo plano",
                wizard_id,
            )

    @api.model
    def _cron_process_pending(self):
        """Cron: procesa las importaciones confirmadas. Una carga que quedó
        "procesando" sin señal de vida (servidor caído o reiniciado) NO se
        reanuda: se marca como interrumpida y hay que volver a empezar. Lo ya
        creado no se duplica: la previsualización lo detecta como ya importado."""
        for wizard in self.search([("state", "=", "processing")]):
            wizard._run_pending()

    def _run_pending(self):
        self.ensure_one()
        if self.state != "processing":
            return
        if self.is_stalled:
            self.state = "interrupted"
            self._notify_user(
                _(
                    "La importación se interrumpió (el servidor dejó de"
                    " responder). Volvé a empezar la carga."
                ),
                "danger",
            )
            self.env.cr.commit()  # pylint: disable=invalid-commit
            return
        # Se procesa con el usuario y la compañía que confirmaron la
        # importación (autor y permisos de los pagos).
        wizard = self.with_user(self.create_uid).with_company(self.company_id)
        try:
            wizard._process_confirm()
        except Exception as exc:  # pylint: disable=broad-except # noqa: BLE001
            self.env.cr.rollback()
            self.env.invalidate_all()
            wizard = self.browse(self.id)
            wizard.write({"state": "interrupted", "process_error": str(exc)})
            wizard._notify_user(
                _("La importación se interrumpió por un error: %s", exc),
                "danger",
            )
            self.env.cr.commit()  # pylint: disable=invalid-commit

    def _process_confirm(self):
        self.ensure_one()
        # Sin chatter: no aporta nada en una carga masiva.
        self = self.with_context(
            tracking_disable=True,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_auto_subscribe_no_notify=True,
        )
        done = 0
        for result_line in self.result_line_ids.filtered(
            lambda r: r.resultado == "pending"
        ):
            self._confirm_one(result_line)
            done += 1
            if done % self._PROGRESS_EVERY == 0:
                self._report_progress(done)
        self.write(
            {
                "ok_count": len(
                    self.result_line_ids.filtered(lambda r: r.resultado == "ok")
                ),
                "error_count": len(
                    self.result_line_ids.filtered(lambda r: r.resultado == "error")
                ),
                "progress_done": done,
                "last_heartbeat": fields.Datetime.now(),
                "state": "done",
            }
        )
        self._notify_user(
            _(
                "Importación finalizada: %(ok)s otros pagos creados y %(err)s con"
                " error.",
                ok=self.ok_count,
                err=self.error_count,
            ),
            "warning" if self.error_count else "success",
        )
        self.env.cr.commit()  # pylint: disable=invalid-commit

    def _notify_user(self, message, notification_type):
        """Avisa con una notificación emergente al usuario que confirmó,
        aunque se haya ido de la pantalla. Es solo un aviso: si falla no debe
        afectar a la importación."""
        self.ensure_one()
        try:
            self.create_uid._bus_send(
                "simple_notification",
                {
                    "title": _("Importación de otros pagos"),
                    "message": message,
                    "type": notification_type,
                    "sticky": True,
                },
            )
        except Exception:  # pylint: disable=broad-except # noqa: BLE001
            _logger.exception(
                "Importación de otros pagos %s: no se pudo enviar la notificación",
                self.id,
            )

    def _report_progress(self, done):
        """Guarda el avance (y lo creado hasta ahora): la barra de progreso lo
        lee desde otra transacción."""
        self.write({"progress_done": done, "last_heartbeat": fields.Datetime.now()})
        self.env.cr.commit()  # pylint: disable=invalid-commit

    def _confirm_one(self, result_line):
        """Crea un otro pago en borrador y registra el resultado en su fila."""
        error = None
        try:
            with self.env.cr.savepoint():
                order = self._create_payment_order(result_line)
            result_line.write({"resultado": "ok", "payment_order_id": order.id})
        except psycopg2.Error as exc:
            error = (exc.pgerror or str(exc)).strip()
        except Exception as exc:  # pylint: disable=broad-except # noqa: BLE001
            error = str(exc)
        if error:
            result_line.write(
                {
                    "resultado": "error",
                    "has_error": True,
                    "error_message": error,
                }
            )

    def _create_payment_order(self, result_line):
        return (
            self.env["account.payment.order"]
            .with_context(default_type="payment", default_other_payment=True)
            .create(self._prepare_order_vals(result_line))
        )

    def _prepare_order_vals(self, result_line):
        journal = result_line.journal_id
        company = journal.company_id
        currency = journal.currency_id or company.currency_id
        return {
            "type": "payment",
            "other_payment": True,
            "journal_id": journal.id,
            "company_id": company.id,
            "date": result_line.fecha,
            "reference": result_line.referencia,
            "name": result_line.referencia,
            "payment_rate_currency_id": currency.id,
            "payment_mode_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": result_line.referencia,
                        "payment_mode_id": result_line.method_journal_id.id,
                        "amount": result_line.importe_metodo,
                        "date": result_line.fecha,
                    },
                )
            ],
            "concept_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": (
                            result_line.concepto_descripcion or result_line.referencia
                        )[:128],
                        "account_id": result_line.account_id.id,
                        "amount": result_line.importe_concepto,
                    },
                )
            ],
        }
