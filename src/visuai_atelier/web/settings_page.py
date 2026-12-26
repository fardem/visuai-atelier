"""Settings page: services, account, two-factor sign-in, folder template, hand-over test, server values, access log."""

import logging
from typing import Any

from fastapi import APIRouter, FastAPI, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool

from .. import totp
from ..config import Settings
from ..db import Database
from ..errors import UserError
from ..folders import LIBRARY_FOLDERS_SETTING, ORDER_SETTING, clean_folder_names, folder_rows
from ..gallery import KINDS
from ..library import recent_library
from ..projects import (FOLDER_TEMPLATE_SETTING, REFERENCES_SETTING, InvalidName, folder_template,
                        parse_folder_template, references_name, standard_folders, validate_name)
from ..connections import CONNECTORS, Factory, apply_config, close_quietly
from ..models import services_with
from ..models.catalog import GROUPS, all_models
from ..service_choice import active_setting, group_services, is_active, save_choice, services_by_group, set_active
from ..services import SERVICES, AccountError, KeyConfig, validate_key, validate_service_url, without_key
from ..storage import STORAGE_SETTING, ticked_storage
from ..users import MIN_PASSWORD_LENGTH
from .deps import current_project, render, usable_services
from .generate import resume_jobs, run_in_worker, service_balance
from .pages import image_or_404, not_found

router = APIRouter()
logger = logging.getLogger("visuai_atelier")

# The keys that web/auth.py change_password puts into ?account_error=.
ACCOUNT_ERRORS = frozenset({
    "account.error.password_wrong",
    "account.error.password_mismatch",
    "account.error.password_short",
    "account.error.throttled",
})
# The keys that web/two_factor.py puts into ?two_factor_error=.
TWO_FACTOR_ERRORS = frozenset({
    "account.error.password_wrong",
    "account.error.throttled",
    "two_factor.error.code",
    "two_factor.error.no_setup",
})
# What save_service puts into ?<service>=.
SERVICE_NOTICES = {"saved": "settings.service.saved", "key_removed": "settings.service.key_removed"}
ACCESS_LOG_ROWS = 50
ACCESS_LOG_SHORT = 10  # rows shown until "Show all"
TEST_IMAGE_LIMIT = 500


def server_rows(settings: Settings) -> list[tuple[str, str]]:
    return [
        ("BASE_DIR", str(settings.base_dir)),
        ("DATA_DIR", str(settings.data_dir)),
        ("PUBLIC_BASE_URL", settings.public_base_url),
        ("WEBTEMP_TTL_MINUTES", str(settings.webtemp_ttl_minutes)),
        ("WEBTEMP_DIRNAME", settings.webtemp_dirname),
        ("WEBTEMP_DELETE_ON_COMPLETE", str(settings.webtemp_delete_on_complete).lower()),
        ("FOLDER_INBOX", settings.folder_inbox),
        ("FOLDER_REFERENCES", settings.folder_references),
        ("FOLDER_IMAGES", settings.folder_images),
        ("FOLDER_ORIGINAL", settings.folder_original),
        ("FOLDER_META", settings.folder_meta),
        ("FOLDER_TRASH", settings.folder_trash),
        ("DEFAULT_LANGUAGE", settings.default_language),
        ("BASE_DIR_MARKER", settings.base_dir_marker or "—"),
        ("ACCESS_LOG_DAYS", str(settings.access_log_days)),
        ("THUMB_CACHE_DAYS", str(settings.thumb_cache_days)),
        ("TRASH_DAYS", str(settings.trash_days)),
        ("THUMBNAIL_WORKERS", str(settings.thumbnail_workers)),
        ("UPLOAD_MAX_MB", str(settings.upload_max_mb)),
        ("UMASK", "—" if settings.umask is None else f"{settings.umask:03o}"),
    ]


def service_groups(db: Database, service: str) -> list[dict[str, Any]]:
    """The model groups of a service: assigned to it or not, and the models that the service does not have."""
    chosen, offered = group_services(db), services_by_group()
    return [{
        "key": key,
        "label": label,
        "chosen": chosen[key] == service,
        "missing": [model.label for model in all_models()
                    if model.group == key and service not in services_with(model.family, model.variant)],
    } for key, label, _ in GROUPS if service in offered[key]]


def service_state(app: FastAPI, service: str) -> dict[str, Any]:
    """What _service_notices.html and _service_check.html show; it changes without a reload."""
    state = app.state
    return {
        "key": service,
        "label": SERVICES[service].label,
        "check": state.service_check.view(service) if service in usable_services(app) else None,
    }


def service_cards(request: Request, shown: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """What the card Services and _service_dialog.html need per service; `shown` holds what a request adds, and opens
    the dialog of its service."""
    state = request.app.state
    cards = []
    for key, connector in CONNECTORS.items():
        config = connector.load(state.db)
        form = {field: getattr(config, field) for field in connector.addresses}
        errors = _field_errors(config.api_key, form)
        cards.append(service_state(request.app, key) | {
            "config": config,
            "active": config.has_key and is_active(state.db, key),
            "broken": config.has_key and bool(errors),
            "groups": service_groups(state.db, key),
            "notice": SERVICE_NOTICES.get(request.query_params.get(key)),
            "active_jobs": state.jobs.active_count(key),
            "form": form,
            "defaults": connector.addresses,
            "open": key in shown,
            "errors": errors,
            "test": None,
        } | shown.get(key, {}))
    return cards


def settings_page_response(
    request: Request,
    status_code: int = 200,
    services: dict[str, dict[str, Any]] | None = None,
    template_text: str | None = None,
    references_text: str | None = None,
    **extra: Any,
) -> HTMLResponse:
    """The whole page; `services` (see service_cards), `template_text` and `references_text` hold what the user
    typed, shown again after a refusal."""
    state = request.app.state
    state.service_check.start_due()  # before the cards are read: they say that a check is running
    settings = state.settings
    project = current_project(request)
    images = [image.rel_path for image in recent_library(settings, settings.base_dir / project, TEST_IMAGE_LIMIT)] if project else []
    with state.db.connect() as conn:
        access = [dict(row) for row in conn.execute(
            "SELECT * FROM webtemp_access ORDER BY id DESC LIMIT ?", (ACCESS_LOG_ROWS,)
        )]
    account_error = request.query_params.get("account_error")
    user = request.state.user
    two_factor = state.users.two_factor(user.id)
    secret = two_factor.pending
    two_factor_error = request.query_params.get("two_factor_error")
    two_factor_extra = {
        "recovery_codes": None,
        "two_factor_notice": "settings.two_factor.disabled" if request.query_params.get("two_factor") == "off" else None,
    } | extra
    return render(
        request,
        "settings.html",
        status_code=status_code,
        service_cards=service_cards(request, services or {}),
        account_saved=request.query_params.get("account") == "saved",
        account_error=account_error if account_error in ACCOUNT_ERRORS else None,
        min_password_length=MIN_PASSWORD_LENGTH,
        two_factor=two_factor,
        # segno writes only the svg element and path data, nothing from the user
        two_factor_qr=Markup(totp.qr_svg(totp.provisioning_uri(secret, user.username))) if secret else None,
        two_factor_key=" ".join(secret[i : i + 4] for i in range(0, len(secret), 4)) if secret else None,
        two_factor_error=two_factor_error if two_factor_error in TWO_FACTOR_ERRORS else None,
        template_text="\n".join(folder_template(state.db, settings)) if template_text is None else template_text,
        template_saved=request.query_params.get("template") == "saved",
        folder_rows=folder_rows(state.db, settings),
        file_kinds=KINDS,
        order_saved=request.query_params.get("order") == "saved",
        references_folder=references_name(state.db) if references_text is None else references_text,
        images_folder=settings.folder_images,
        server_rows=server_rows(settings),
        ttl_minutes=settings.webtemp_ttl_minutes,
        images=images,
        access=access,
        access_short=ACCESS_LOG_SHORT,
        access_all=request.query_params.get("access") == "all",
        **two_factor_extra,
    )


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    response = settings_page_response(request)
    response.headers["Cache-Control"] = "no-store"  # Back would show the services as they were on the first visit
    return response


def _field_errors(api_key: str, addresses: dict[str, str]) -> dict[str, str]:
    """Field → text key of what is wrong with it."""
    errors = {}
    for field, value in {"api_key": api_key, **addresses}.items():
        try:
            validate_key(value) if field == "api_key" else validate_service_url(value)
        except UserError as exc:
            errors[field] = exc.key
    return errors


def _save_and_apply(app: FastAPI, service: str, api_key: str | None,
                    addresses: dict[str, str]) -> tuple[KeyConfig | None, bool]:
    """The saved config and apply_config's result; (None, False) and nothing saved if jobs of the service run while
    the key is to be removed. The first key switches the service on.
    """
    state = app.state
    connector = CONNECTORS[service]
    # Held from the check to the swap, so no job is created in between (web/generate.py create_job_with_key).
    with state.service_lock:
        if api_key == "" and state.jobs.active_count(service) > 0:
            return None, False
        first_key = bool(api_key) and not connector.load(state.db).has_key
        config = connector.save(state.db, api_key, **addresses,
                                also={active_setting(service): True} if first_key else None)
        return config, apply_config(app, service, config)


def _balance_check(service: str, account: Any, api_key: str) -> dict[str, Any]:
    if account is None:
        return {"state": "no_key"}
    try:
        credits = account.get_balance()
    except AccountError as exc:
        return {"state": "failed", "error": without_key(str(exc), api_key)}
    return {"state": "ok", "balance": SERVICES[service].micros(credits)}


def _trial(service: str, factory: Factory, config: KeyConfig) -> dict[str, Any]:
    """Ask for the balance with clients built only for this check; the running ones stay as they are."""
    if not config.has_key:
        return {"state": "no_key"}
    client, account = factory(config)
    try:
        return _balance_check(service, account, config.api_key)
    finally:
        close_quietly(client)
        close_quietly(account)


def _service_or_404(service: str) -> str:
    if service not in SERVICES:
        raise not_found()
    return service


@router.post("/settings/services/choice")
async def save_service_choice(request: Request) -> Response:
    """One field `group-<key>` per model group, sent by the card after every click."""
    form = await request.form()
    save_choice(request.app.state.db, {key: str(form.get(f"group-{key}", "")) for key, _, _ in GROUPS})
    return Response(status_code=204)


@router.post("/settings/services/{service}", response_model=None)
async def save_service(
    request: Request,
    service: str,
    api_key: str = Form(""),
    remove_key: str = Form(""),
) -> HTMLResponse | RedirectResponse:
    """Empty `api_key` keeps the stored key; the remove form sends only `remove_key=1`."""
    app = request.app
    connector = CONNECTORS[_service_or_404(service)]
    stored = connector.load(app.state.db)
    sent = await request.form()
    form = {field: str(sent.get(field, getattr(stored, field))) for field in connector.addresses}
    removing = remove_key == "1"
    new_key = "" if removing else api_key.strip() or None
    errors = _field_errors(stored.api_key if new_key is None else new_key, form)
    if not errors and new_key is None and not stored.has_key and all(
            validate_service_url(value) == getattr(stored, field) for field, value in form.items()):
        errors = {"api_key": "settings.service.error.key_missing"}  # nothing to save
    if errors:
        return await run_in_threadpool(settings_page_response, request, 400,
                                       services={service: {"form": form, "errors": errors}})
    config, first_client = await run_in_threadpool(_save_and_apply, app, service, new_key, form)
    if config is None:
        errors = {"remove_key": "settings.service.error.jobs_running"}
        return await run_in_threadpool(settings_page_response, request, 409, services={service: {"errors": errors}})
    if first_client:
        run_in_worker(app, resume_jobs, app, service)
    if new_key:
        result = await run_in_threadpool(_balance_check, service, app.state.accounts[service], new_key)
        return await run_in_threadpool(settings_page_response, request,
                                       services={service: {"test": result | {"saved": True}}})
    notice = "key_removed" if removing else "saved"
    return RedirectResponse(f"/settings?{service}={notice}#service-{service}", status_code=303)


def _state_response(request: Request, service: str, **extra: Any) -> HTMLResponse:
    """The parts of the page that depend on the check of the service and on whether it is switched on."""
    return render(request, "_service_state.html", card=service_state(request.app, service),
                  check_unread=request.app.state.service_check.unread(),
                  usable_labels=[SERVICES[key].label for key in usable_services(request.app)], **extra)


@router.post("/settings/services/{service}/active", response_class=HTMLResponse)
def switch_service(request: Request, service: str, active: str = Form("")) -> Response:
    """Without `active=1` the service is switched off: a tick that is not set sends no field."""
    state = request.app.state
    connector = CONNECTORS[_service_or_404(service)]
    with state.service_lock:  # no key is saved or removed in between
        if active == "1" and not connector.load(state.db).has_key:
            return Response(status_code=409)
        set_active(state.db, service, active == "1")
    state.service_check.start_due()
    return _state_response(request, service, balance=True)


@router.get("/settings/services/{service}/balance", response_class=HTMLResponse)
def balance_left(request: Request, service: str) -> HTMLResponse:
    return render(request, "_service_balance.html", balance=service_balance(request.app, _service_or_404(service)))


@router.post("/settings/services/{service}/test", response_class=HTMLResponse)
async def check_connection(request: Request, service: str, api_key: str = Form("")) -> HTMLResponse:
    """The balance with the values in the form, saved or not; an empty key field uses the stored key."""
    app = request.app
    connector = CONNECTORS[_service_or_404(service)]
    sent = await request.form()
    addresses = {}
    for field in connector.addresses:
        try:
            addresses[field] = validate_service_url(str(sent.get(field, "")))
        except UserError as exc:
            return render(request, "_service_test.html", test={"state": "bad_url", "field": field, "key": exc.key})
    try:
        key = validate_key(api_key.strip() or connector.load(app.state.db).api_key)
    except UserError as exc:
        return render(request, "_service_test.html", test={"state": "bad_key", "key": exc.key})
    config = connector.config(key, **addresses)
    result = await run_in_threadpool(_trial, service, app.state.factories[service], config)
    return render(request, "_service_test.html", test=result)


@router.get("/settings/services/{service}/check", response_class=HTMLResponse)
def check_state(request: Request, service: str) -> HTMLResponse:
    """Asked by the dialog of the service while the check runs."""
    return _state_response(request, _service_or_404(service))


@router.post("/settings/services/{service}/check/read")
def mark_check_read(request: Request, service: str, checked_at: str = Form(...)) -> RedirectResponse:
    """`checked_at` names the result on the page: the findings of a newer one stay unread."""
    request.app.state.service_check.mark_read(_service_or_404(service), checked_at)
    return RedirectResponse(f"/settings#service-{service}", status_code=303)


@router.post("/settings/folder-template", response_model=None)
def save_folder_template(request: Request, references: str | None = Form(None),
                         folders: str = Form("")) -> HTMLResponse | RedirectResponse:
    state = request.app.state
    references = references_name(state.db) if references is None else references.strip()
    try:
        if references.casefold() in {name.casefold() for name in standard_folders(state.settings)}:
            raise InvalidName(references, "projects.error.invalid_name")
        validate_name(references)
    except InvalidName:
        return settings_page_response(request, 400, template_text=folders, references_text=references,
                                      references_error=True)
    try:
        paths = parse_folder_template(folders, state.settings, references)
    except UserError as exc:
        return settings_page_response(request, 400, template_text=folders, references_text=references,
                                      template_error=exc)
    state.db.set_settings({REFERENCES_SETTING: references, FOLDER_TEMPLATE_SETTING: paths})
    return RedirectResponse("/settings?template=saved#folder-template", status_code=303)


@router.post("/settings/folder-order")
def save_folder_order(request: Request, order: list[str] = Form([]), folders: list[str] = Form([]),
                      kinds: list[str] = Form([])) -> RedirectResponse:
    """`order` holds every row, `folders` the ones ticked for the Library, `kinds` ticks such as `Extras/audio`."""
    state = request.app.state
    inbox = state.settings.folder_inbox
    rows = clean_folder_names(order, inbox)
    state.db.set_settings({ORDER_SETTING: rows,
                           LIBRARY_FOLDERS_SETTING: clean_folder_names(folders, inbox),
                           STORAGE_SETTING: ticked_storage(state.db, state.settings, rows, kinds)})
    state.overview.forget_all()
    return RedirectResponse("/settings?order=saved#folder-order", status_code=303)


@router.post("/settings/webtemp-test", response_class=HTMLResponse)
def webtemp_test_link(request: Request, path: str = Form(...)) -> HTMLResponse:
    project = current_project(request)
    if project is None:
        raise not_found()
    file = image_or_404(request, project, path)
    try:
        publication = request.app.state.handover.publish([file])
    except ValueError:
        return settings_page_response(request, 400, test_error="settings.test.error", selected_path=path)
    except OSError as exc:
        logger.warning("publishing %s failed: %s", file, exc)
        return settings_page_response(request, 500, test_error="error.file_system", selected_path=path)
    return settings_page_response(
        request,
        selected_path=path,
        test_link=publication.urls[0],
        test_expires=publication.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
    )
