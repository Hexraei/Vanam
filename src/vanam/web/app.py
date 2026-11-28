"""FastAPI review app v0: event queue, event card, Accept/Correct/Skip/Mark empty/Undo.

Security (section 10 step 8): every page and frame route requires a session; sessions are
HMAC-signed HttpOnly SameSite=Strict cookies; state-changing POSTs require a CSRF token and a
matching Origin/Host; passwords are scrypt via vanam.users with lockout; originals and frames
are served only through role- and restriction-checked routes. English only for now (M8 adds
Tamil). Runs fully offline: no external assets.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import replace

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from vanam.db.repo import connect
from vanam.project import DB_FILE, Project
from vanam.review import (
    PRIORITY_ORDER,
    RESTRICTED_VIEW_ROLES,
    ReviewError,
    _latest_action,
    queue_events,
    record_review,
    undo_last,
)
from vanam.users import AuthError, authenticate
from vanam.web.i18n import LANG_COOKIE, lang_from_cookies, t

SESSION_COOKIE = "vanam_session"
SESSION_TTL_S = 12 * 3600

CSS = """
body { font-family: sans-serif; margin: 0; background: #f4f1ea; color: #222; }
header { background: #2d5a34; color: #fff; padding: 10px 16px; display: flex;
         justify-content: space-between; align-items: center; flex-wrap: wrap;
         gap: 4px 14px; font-size: 16px; }
header a { color: #cfe6cf; }
header .langs a { margin: 0 4px; }
header .who { margin-left: auto; }
.banner { background: #b3261e; color: #fff; padding: 10px 20px; font-weight: bold; }
.cov { padding: 4px 20px; font-size: 14px; }
.cov.partial, .cov.none { background: #8a6d00; color: #fff; }
main { padding: 16px 20px 160px; }
main.queue a.card { display: block; background: #fff; border: 1px solid #ccc; border-radius: 8px;
  padding: 14px 18px; margin: 10px 0; text-decoration: none; color: #222; font-size: 18px; }
.prio { display: inline-block; padding: 2px 10px; border-radius: 12px; color: #fff;
  font-size: 14px; margin-right: 8px; }
.prio.protection { background: #b3261e; } .prio.uncertain { background: #8a6d00; }
.prio.normal { background: #2d5a34; } .prio.low { background: #777; }
.flags { color: #555; font-size: 14px; }
.focusbox { position: relative; max-width: 1100px; margin: 10px auto; }
.focusbox img { width: 100%; display: block; border: 1px solid #999; cursor: zoom-in;
  image-rendering: auto; }
.focusbox.zoomed { max-width: none; overflow: auto; }
.focusbox.zoomed img { width: auto; max-width: none; cursor: zoom-out; }
.thumbstrip { display: flex; gap: 6px; overflow-x: auto; padding: 6px 0; }
.thumbstrip a img { height: 84px; display: block; border: 2px solid #999; }
.thumbstrip a.active img { border-color: #2d5a34; border-width: 3px; }
.thumbstrip a.restrictedthumb { display: inline-block; height: 84px; width: 112px;
  background: #ccc; color: #555; font-size: 12px; text-align: center; line-height: 84px;
  border: 2px solid #999; text-decoration: none; }
.framenav { display: flex; gap: 14px; align-items: center; margin: 6px 0;
  font-size: 18px; }
.reviewbar { position: sticky; bottom: 0; background: #fff; border-top: 3px solid #2d5a34;
  padding: 10px 6px; z-index: 10; box-shadow: 0 -2px 8px rgba(0,0,0,0.15); }
.reviewlabels { max-height: 100px; overflow-y: auto; border-bottom: 1px solid #ddd; }

.zoomhint { font-size: 13px; color: #555; }
.box { position: absolute; border: 3px solid #e02020; box-sizing: border-box;
  overflow: visible; }
.boxlabel { position: absolute; top: 0; left: 0; background: #e02020; color: #fff;
  font-size: 12px; padding: 0 4px; white-space: nowrap; }
.prio.incomplete { background: #8a6d00; }
button.act { font-size: 22px; padding: 14px 26px; margin: 6px; border-radius: 8px;
  border: 2px solid #2d5a34; background: #fff; cursor: pointer; }
button.act:hover { background: #e3efe3; }
.sugg { font-size: 18px; margin: 4px 0; }
label.lab { font-size: 18px; display: block; margin: 4px 0; }
small.key { color: #666; }
@media (max-width: 600px) {
  button.act { font-size: 16px; padding: 10px 12px; margin: 3px; }
  label.lab { font-size: 16px; }
  .reviewbar { padding: 6px 4px; }
  .reviewlabels { max-height: 86px; }
}
form.inline { display: inline; }
"""


def _esc(value) -> str:
    return html.escape(str(value))


class WebApp:
    def __init__(self, project: Project):
        # Own connection usable from the ASGI thread pool; the lock below serializes all
        # request handling so SQLite never sees concurrent use (D-038). self.project carries
        # this connection so helpers (users, review) stay in the web thread's connection too.
        self.conn = connect(project.root / DB_FILE, any_thread=True)
        self.project = replace(project, conn=self.conn)
        self.lock = threading.RLock()
        secret = self.conn.execute(
            "SELECT value FROM app_setting WHERE key='web_secret'").fetchone()
        if secret is None:
            with self.conn:
                self.conn.execute("INSERT INTO app_setting(key, value) VALUES ('web_secret', ?)",
                                  (secrets.token_hex(32),))
            secret = self.conn.execute(
                "SELECT value FROM app_setting WHERE key='web_secret'").fetchone()
        self.secret = bytes.fromhex(secret[0])

    # --- sessions -----------------------------------------------------
    def _sign(self, payload: str) -> str:
        return hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()

    def make_session(self, user_id: int) -> str:
        payload = f"{user_id}:{int(time.time()) + SESSION_TTL_S}:{secrets.token_hex(8)}"
        return f"{payload}:{self._sign(payload)}"

    def read_session(self, token: str | None) -> sqlite3.Row | None:
        if not token:
            return None
        try:
            user_id, expiry, _nonce, sig = token.rsplit(":", 3)
            payload = f"{user_id}:{expiry}:{_nonce}"
            if not hmac.compare_digest(sig, self._sign(payload)):
                return None
            if int(expiry) < time.time():
                return None
            return self.conn.execute("SELECT * FROM app_user WHERE id=?",
                                     (int(user_id),)).fetchone()
        except (ValueError, AttributeError):
            return None

    def csrf_token(self, token: str) -> str:
        return self._sign("csrf:" + token)[:32]

    def check_csrf(self, session_token: str, supplied: str) -> bool:
        return hmac.compare_digest(self.csrf_token(session_token), supplied or "")

    # --- data ---------------------------------------------------------
    def event_detail(self, event_id: int) -> dict | None:
        e = self.conn.execute(
            """SELECT e.*, c.code AS camera_code FROM event e
               LEFT JOIN camera c ON c.id = e.camera_id WHERE e.id=?""",
            (event_id,)).fetchone()
        if e is None:
            return None
        suggestions = self.conn.execute(
            """SELECT es.*, mr.is_mock FROM event_suggestion es
               JOIN model_run mr ON mr.id = es.model_run_id
               WHERE es.event_id=? ORDER BY es.rank""", (event_id,)).fetchall()
        frames = self.conn.execute(
            """SELECT DISTINCT f.id, f.frame_relpath, f.t_offset_s, m.stored_relpath,
                      m.kind, c.restricted, c.captured_utc, c.captured_corrected_utc,
                      c.timestamp_quality
               FROM event_capture ec
               JOIN capture c ON c.id = ec.capture_id
               JOIN media m ON m.id = c.media_id
               LEFT JOIN frame f ON f.media_id = m.id
               WHERE ec.event_id=? ORDER BY f.id IS NULL, f.id""",
            (event_id,)).fetchall()
        detections = {}
        for f in frames:
            if f["id"] is None:
                continue
            dets = self.conn.execute(
                "SELECT id, category, conf, bbox_json FROM detection WHERE frame_id=? "
                "AND model_run_id=(SELECT max(model_run_id) FROM frame_analysis "
                "WHERE frame_id=? AND stage='detect' AND state='done')",
                (f["id"], f["id"])).fetchall()
            detections[f["id"]] = dets
        captures = self.conn.execute(
            """SELECT c.captured_utc, c.captured_corrected_utc, c.timestamp_quality
               FROM event_capture ec JOIN capture c ON c.id=ec.capture_id
               WHERE ec.event_id=? ORDER BY c.id""", (event_id,)).fetchall()
        return {"event": e, "suggestions": suggestions, "frames": frames,
                "detections": detections, "captures": captures}


def create_app(project: Project) -> FastAPI:
    web = WebApp(project)
    app = FastAPI(title="Vanam review", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def serialize(request, call_next):
        with web.lock:
            return await call_next(request)

    def current_user(request: Request) -> sqlite3.Row | None:
        return web.read_session(request.cookies.get(SESSION_COOKIE))

    def require_user(request: Request) -> sqlite3.Row | RedirectResponse:
        user = current_user(request)
        if user is None:
            return RedirectResponse("/login", status_code=303)
        return user

    def check_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is None:
            return True  # non-browser clients; CSRF token still required
        host = request.headers.get("host", "")
        scheme, _, rest = origin.partition("://")
        return scheme in ("http", "https") and rest == host

    def page(title: str, body: str, user=None, mock: bool = False,
             coverage: str | None = None, main_class: str = "", lang: str = "en") -> str:
        banner = f'<div class="banner">{_esc(t(lang, "mock_banner"))}</div>' if mock else ""
        cov = (f'<div class="cov {_esc(coverage)}">{_esc(t(lang, "detection_coverage"))}: '
               f'{_esc(coverage)}'
               + (f" - {_esc(t(lang, 'coverage_note'))}"
                  if coverage in ("partial", "none") else "") + "</div>") if coverage else ""
        who = (f'{_esc(user["name"])} ({_esc(user["role"])}) '
               '<form class="inline" method="post" action="/logout">'
               f'<button type="submit">{_esc(t(lang, "log_out"))}</button></form>'
               ) if user else ""
        who = f"<span class='who'>{who}</span>" if who else ""
        langs = (" <span class='langs'><a href='/lang/en'>EN</a>|"
                 "<a href='/lang/ta'>TA</a></span>")
        return (f"<!doctype html><html lang='{_esc(lang)}'><head><meta charset='utf-8'>"
                f"<title>{_esc(title)}</title>"
                f"<style>{CSS}</style></head><body>"
                f"<header><b>Vanam</b> <a href='/'>{_esc(t(lang, 'app_queue'))}</a>"
                f"{langs}<span>{who}</span></header>"
                f"{banner}{cov}<main class='{main_class}'>{body}</main></body></html>")

    @app.get("/lang/{code}")
    async def set_lang(code: str, request: Request):
        resp = RedirectResponse(request.headers.get("referer") or "/", status_code=303)
        if code in ("en", "ta"):
            resp.set_cookie(LANG_COOKIE, code, httponly=True, samesite="strict")
        return resp

    # --- auth ---------------------------------------------------------
    @app.get("/login", response_class=HTMLResponse)
    async def login_form(request: Request):
        lang = lang_from_cookies(dict(request.cookies))
        return page(t(lang, "log_in"), f"""
<h1>{_esc(t(lang, "log_in"))}</h1>
<form method="post" action="/login">
<label class="lab">{_esc(t(lang, "name"))} <input name="username" autofocus></label>
<label class="lab">{_esc(t(lang, "password"))} <input name="password" type="password"></label>
<button class="act" type="submit">{_esc(t(lang, "log_in"))}</button>
</form>""", lang=lang)

    @app.post("/login")
    async def login(request: Request, username: str = Form(""), password: str = Form("")):
        try:
            user = authenticate(web.project, username.strip(), password)
        except AuthError as e:
            lang = lang_from_cookies(dict(request.cookies))
            return HTMLResponse(page(t(lang, "log_in"),
                                     f"<h1>{_esc(t(lang, 'log_in'))}</h1><p>{_esc(e)}</p>"
                                     f"<p><a href='/login'>{_esc(t(lang, 'try_again'))}"
                                     "</a></p>", lang=lang),
                                status_code=403)
        token = web.make_session(user.id)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict")
        return resp

    @app.post("/logout")
    async def logout(request: Request):
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    # --- queue --------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def queue(request: Request):
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        lang = lang_from_cookies(dict(request.cookies))
        items = queue_events(web.project)
        mock = web.conn.execute(
            "SELECT is_mock FROM model_run ORDER BY id DESC LIMIT 1").fetchone()
        rows = []
        for it in items:
            flags = []
            if it.has_person:
                flags.append(t(lang, "flag_person"))
            if it.has_vehicle:
                flags.append(t(lang, "flag_vehicle"))
            if it.time_unknown:
                flags.append(t(lang, "time_unknown"))
            if it.analysis_coverage != "complete":
                flags.append(f"analysis {it.analysis_coverage}")
            label = (f"{_esc(it.top_label)} (fused score {it.top_score:.2f})"
                     if it.top_label else t(lang, "no_suggestion"))
            cov_badge = ("" if it.analysis_coverage == "complete" else
                         "<span class='prio incomplete'>analysis "
                         f"{it.analysis_coverage}</span>")
            rows.append(
                f"<a class='card' href='/events/{it.event_id}'>"
                f"<span class='prio {it.priority_class}'>{it.priority_class}</span>"
                f"{cov_badge}"
                f"#{it.event_id} {label} "
                f"<span class='flags'>{_esc(it.camera_code or 'no camera')} | "
                f"{_esc(it.start_utc or 'time unknown')} | "
                f"{', '.join(flags) or 'no flags'}</span></a>")
        body = (f"<h1>{_esc(t(lang, 'review_queue'))}</h1>" + ("".join(rows) if rows else
                f"<p>{_esc(t(lang, 'nothing_pending'))}</p>"))
        return page(t(lang, "app_queue"), body, user=user, mock=bool(mock and mock[0]),
                    main_class="queue", lang=lang)

    # --- event card ---------------------------------------------------
    @app.get("/events/{event_id}", response_class=HTMLResponse)
    async def event_card(request: Request, event_id: int):
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        lang = lang_from_cookies(dict(request.cookies))
        detail = web.event_detail(event_id)
        if detail is None:
            return HTMLResponse(page(t(lang, "event_not_found"),
                                     f"<h1>{_esc(t(lang, 'event_not_found'))}</h1>",
                                     lang=lang), status_code=404)
        e = detail["event"]
        token = request.cookies.get(SESSION_COOKIE, "")
        csrf = web.csrf_token(token)
        restricted = bool(e["has_person"] or e["has_vehicle"]
                          or any(f["restricted"] for f in detail["frames"]))
        may_view = user["role"] in RESTRICTED_VIEW_ROLES
        newest_run = web.conn.execute(
            "SELECT is_mock FROM model_run ORDER BY id DESC LIMIT 1").fetchone()
        mock = bool(newest_run and newest_run[0]) or any(
            s["is_mock"] for s in detail["suggestions"])

        sugg_html = "".join(
            f"<div class='sugg'>#{s['rank']} {_esc(s['label'])} "
            f"(score {s['fused_score']:.2f} - a fused score is not a probability of correctness)"
            f"</div>" for s in detail["suggestions"]) or "<p>No suggestions.</p>"
        frames = [f for f in detail["frames"] if f["id"] is not None]
        if not frames:
            frames_html = "<p>(no frames extracted yet)</p>"
        else:
            try:
                focus_i = min(max(0, int(request.query_params.get("f", "0"))),
                              len(frames) - 1)
            except ValueError:
                focus_i = 0
            focus = frames[focus_i]

            def frame_boxes(fid: int) -> str:
                boxes = ""
                for d in detail["detections"].get(fid, []):
                    try:
                        x, y, w, hbox = json.loads(d["bbox_json"])
                    except (ValueError, TypeError):
                        continue
                    boxes += (f"<div class='box' style='left:{x*100:.2f}%;top:{y*100:.2f}%;"
                              f"width:{w*100:.2f}%;height:{hbox*100:.2f}%'>"
                              f"<span class='boxlabel' style='"
                              f"{'left:auto;right:0;' if x > 0.65 else ''}'>"
                              f"box #{d['id']}: {_esc(d['category'])} "
                              f"{d['conf']:.2f}</span></div>")
                return boxes

            def q(i: int) -> str:
                return f"/events/{e['id']}?f={i}"

            if restricted and not may_view:
                focus_html = ("<p><b>Restricted image</b> (person/vehicle): hidden for your "
                              "role.</p>")
            else:
                focus_html = (
                    f"<div class='focusbox' id='focusbox'>"
                    f"<img src='/frames/{focus['id']}'>"
                    f"{frame_boxes(focus['id'])}</div>"
                    "<div class='zoomhint'>Click the image to zoom to full resolution and "
                    "back.</div>")
            nav = [f"<span>frame {focus_i + 1} of {len(frames)}</span>"]
            if focus_i > 0:
                nav.insert(0, f"<a class='act2' href='{q(focus_i - 1)}'>&larr; prev</a>")
            if focus_i < len(frames) - 1:
                nav.append(f"<a class='act2' href='{q(focus_i + 1)}'>next &rarr;</a>")
            thumbs = ""
            for i, f in enumerate(frames):
                cls = " class='active'" if i == focus_i else ""
                if restricted and not may_view:
                    thumbs += (f"<a class='restrictedthumb' href='{q(i)}'{cls}>"
                               f"hidden</a>")
                else:
                    thumbs += (f"<a href='{q(i)}'{cls}>"
                               f"<img src='/frames/{f['id']}' loading='lazy'></a>")
            frames_html = (focus_html + f"<div class='framenav'>{''.join(nav)}</div>"
                           f"<div class='thumbstrip'>{thumbs}</div>")
        caps = detail["captures"]
        qualities = sorted({c["timestamp_quality"] for c in caps})
        raws = sorted(c["captured_utc"] for c in caps if c["captured_utc"])
        times = (f"{len(caps)} capture(s), times "
                 f"{_esc(raws[0])} .. {_esc(raws[-1])}" if raws else
                 f"{len(caps)} capture(s), no capture times")
        times += (f" | corrected values applied | quality: {_esc(', '.join(qualities))}"
                  if any(c["captured_corrected_utc"] for c in caps)
                  else f" | quality: {_esc(', '.join(qualities))}")
        labels = [s["label"] for s in detail["suggestions"]]
        checks = "".join(
            f"<label class='lab'><input type='checkbox' name='labels' value='{_esc(lbl)}' "
            f"checked> {_esc(lbl)}</label>" for lbl in labels)
        detection_options = "".join(
            f"<option value='{d['id']}'>box #{d['id']} (frame {fid})</option>"
            for fid, dets in detail['detections'].items() for d in dets)
        box_form = "" if restricted and not may_view else (
            "<details><summary>Label one specific detection box</summary>"
            "<p>For Correct only: uncheck suggestions and enter exactly one label. "
            "An event label otherwise stays event-level.</p>"
            "<select name='detection_id'><option value=''>Whole event (default)</option>"
            + detection_options + "</select></details>")
        cov_badge = ("" if e["analysis_coverage"] == "complete" else
                     f" <span class='prio incomplete'>analysis "
                     f"{e['analysis_coverage']}</span>")
        if restricted and not may_view:
            body = f"""
<h1>Event #{e['id']} <span class="prio {e['priority_class']}">{e['priority_class']}</span>
{cov_badge}</h1>
<p class="flags">Camera: {_esc(e['camera_code'] or 'unknown')} |
 start: {_esc(e['start_utc'] or 'unknown')} | state: {_esc(e['review_state'])}</p>
<p><small>{times}</small></p>
{frames_html}
<p><b>Restricted event.</b> Your role may not view this imagery, so Accept, Reject,
Correct and Mark empty are disabled: they would be blind labels. Skip to route this
event to a role that may view restricted imagery.</p>
<div class="reviewbar">
<form method="post" action="/events/{e['id']}/review">
<input type="hidden" name="csrf" value="{csrf}">
<button class="act" name="action" value="skip">{_esc(t(lang, "skip"))}
 <small class="key">[s]</small></button>
</form>
</div>
<p><a href="/">Back to queue</a></p>"""
            return page(t(lang, "app_event"), body, user=user, lang=lang,
                        mock=bool(mock), main_class="event")
        primary = _latest_action(web.conn, e["id"])
        second_review_html = ""
        if (primary is not None and primary["action"] in ("accept", "correct")
                and primary["user_id"] != user["id"]):
            second_review_html = f"""
<h2>Independent second review</h2>
<p>Another reviewer left a standing human label on this event. Judge the imagery
yourself and enter the labels you independently find (comma separated). Agreement
strengthens the label record; disagreement appends an invalidation so the primary
action is excluded from future exports. This records agreement, not truth.</p>
<form method="post" action="/events/{e['id']}/second-review">
<input type="hidden" name="csrf" value="{csrf}">
<label class="lab">Your independent labels <input name="labels" required></label>
<button class="act" type="submit">Record second review</button>
</form>"""
        body = f"""
<h1>Event #{e['id']} <span class="prio {e['priority_class']}">{e['priority_class']}</span>
{cov_badge}</h1>
<p class="flags">Camera: {_esc(e['camera_code'] or 'unknown')} |
 start: {_esc(e['start_utc'] or 'unknown')} | state: {_esc(e['review_state'])}
 {"| TIME UNKNOWN" if e['time_unknown'] else ""}</p>
<p><small>{times}</small></p>
{frames_html}
<h2>Suggestions</h2>{sugg_html}
<p>What is it? If a suggestion is wrong, reject it, then enter the correct label and
choose Correct. If you cannot tell, leave it rejected for relabelling.</p>
<div class="reviewbar">
<form method="post" action="/events/{e['id']}/review">
<input type="hidden" name="csrf" value="{csrf}">
<div class="reviewlabels">{checks}</div>
{box_form}
<label class="lab">Other label (comma separated, for Correct)
 <input name="extra_labels"></label>
<button class="act" name="action" value="accept">{_esc(t(lang, "accept"))}
 <small class="key">[a]</small></button>
<button class="act" name="action" value="reject">No / Reject</button>
<button class="act" name="action" value="correct">{_esc(t(lang, "correct"))}
 <small class="key">[c]</small></button>
<button class="act" name="action" value="skip">{_esc(t(lang, "skip"))}
 <small class="key">[s]</small></button>
<button class="act" name="action" value="mark_empty">{_esc(t(lang, "mark_empty"))}
 <small class="key">[e]</small></button>
</form>
<form method="post" action="/events/{e['id']}/undo">
<input type="hidden" name="csrf" value="{csrf}">
<button class="act" type="submit">{_esc(t(lang, "undo"))} <small class="key">[u]</small></button>
</form>
</div>
{second_review_html}
<p><a href="/">Back to queue</a></p>
<script>
const fb = document.getElementById('focusbox');
if (fb) fb.addEventListener('click', () => fb.classList.toggle('zoomed'));
const FOCUS_I = {focus_i if frames else 0};
const N_FRAMES = {len(frames)};
document.addEventListener('keydown', (ev) => {{
  if (ev.target.tagName === 'INPUT' && ev.target.type === 'text') return;
  const map = {{'a':'accept','c':'correct','s':'skip','e':'mark_empty'}};
  if (map[ev.key]) {{
    const f = document.querySelector('form[action$="/review"]');
    const b = document.createElement('input');
    b.type='hidden'; b.name='action'; b.value=map[ev.key]; f.appendChild(b); f.submit();
  }}
  if (ev.key === 'u') document.querySelector('form[action$="/undo"]').submit();
  if (ev.key === 'ArrowLeft' && FOCUS_I > 0)
    location.search = '?f=' + (FOCUS_I - 1);
  if (ev.key === 'ArrowRight' && FOCUS_I < N_FRAMES - 1)
    location.search = '?f=' + (FOCUS_I + 1);
}});
</script>"""
        nxt = web.conn.execute(
            f"""SELECT id FROM event WHERE grouping_run_id=? AND review_state='pending'
                ORDER BY {PRIORITY_ORDER}, start_utc IS NULL, start_utc, id LIMIT 1""",
            (e["grouping_run_id"],)).fetchone()
        if nxt:
            body = f"<link rel='prefetch' href='/events/{nxt[0]}'>" + body
        return page(f"Event {event_id}", body, user=user, mock=mock,
                    coverage=e["analysis_coverage"])

    # --- frame serving --------------------------------------------------
    @app.get("/frames/{frame_id}")
    async def frame_image(request: Request, frame_id: int):
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        row = web.conn.execute(
            """SELECT f.frame_relpath, m.stored_relpath, m.kind, c.restricted, c.id AS cap_id
               FROM frame f
               JOIN media m ON m.id=f.media_id JOIN capture c ON c.media_id=m.id
               WHERE f.id=? LIMIT 1""", (frame_id,)).fetchone()
        if row is None:
            return Response("frame not found", status_code=404)
        restricted = bool(row["restricted"]) or web.conn.execute(
            """SELECT 1 FROM event_capture ec JOIN event e ON e.id=ec.event_id
               WHERE ec.capture_id=? AND (e.has_person=1 OR e.has_vehicle=1) LIMIT 1""",
            (row["cap_id"],)).fetchone()
        if restricted and user["role"] not in RESTRICTED_VIEW_ROLES:
            return Response("restricted", status_code=403)
        # Image captures are their own frame (frame_relpath NULL); videos use extracted JPEGs.
        relpath = row["frame_relpath"] or (
            row["stored_relpath"] if row["kind"] == "image" else None)
        if relpath is None:
            return Response("frame not found", status_code=404)
        path = web.project.root / relpath
        if not path.is_file() or not path.resolve().is_relative_to(web.project.root):
            return Response("frame not found", status_code=404)
        media_type = ("image/jpeg" if relpath.lower().endswith((".jpg", ".jpeg"))
                      else "application/octet-stream")
        return Response(path.read_bytes(), media_type=media_type)

    def _hidden_restricted(user: sqlite3.Row, event_id: int) -> bool:
        e = web.conn.execute("SELECT has_person, has_vehicle FROM event WHERE id=?",
                             (event_id,)).fetchone()
        if e is None:
            return False
        restricted = bool(e["has_person"] or e["has_vehicle"] or web.conn.execute(
            "SELECT 1 FROM event_capture ec JOIN capture c ON c.id=ec.capture_id "
            "WHERE ec.event_id=? AND c.restricted=1 LIMIT 1", (event_id,)).fetchone())
        return restricted and user["role"] not in RESTRICTED_VIEW_ROLES

    # --- review actions -------------------------------------------------
    @app.post("/events/{event_id}/review")
    async def review(request: Request, event_id: int, action: str = Form(""),
                     csrf: str = Form(""),  # noqa: B008 - FastAPI form defaults are idiomatic
                     labels: list[str] = Form([]),  # noqa: B008
                     extra_labels: str = Form(""), detection_id: str = Form("")):
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        token = request.cookies.get(SESSION_COOKIE, "")
        if not check_origin(request) or not web.check_csrf(token, csrf):
            return HTMLResponse(page("Forbidden", "<h1>Forbidden</h1>"), status_code=403)
        if action not in ("accept", "reject", "correct", "skip", "mark_empty"):
            return HTMLResponse(page("Cannot save", "<h1>Cannot save</h1>"
                                     "<p>Unknown action.</p>"), status_code=400)
        if action != "skip" and _hidden_restricted(user, event_id):
            return HTMLResponse(
                page("Cannot save",
                     "<h1>Cannot save</h1><p>This event contains restricted "
                     "(person/vehicle) imagery that your role may not view, so you cannot "
                     "accept, reject, correct or mark it empty: those actions would be blind "
                     "labels. Skip it so it is routed to a role that may view it.</p>"),
                status_code=400)
        chosen = [str(lbl) for lbl in labels]
        chosen += [x.strip() for x in extra_labels.split(",") if x.strip()]
        rejected_ids = None
        if action == "reject":
            rejected_ids = [r["id"] for r in web.project.conn.execute(
                "SELECT id,label FROM event_suggestion WHERE event_id=?", (event_id,))
                if r["label"] in chosen]
            chosen = []
        if action == "skip" or action == "mark_empty":
            chosen = []
        try:
            record_review(web.project, event_id, action, user_id=user["id"], labels=chosen,
                          rejected_suggestion_ids=rejected_ids,
                          detection_id=int(detection_id) if detection_id.isdigit() else None,
                          actor=f"web:{user['name']}")
        except ReviewError as exc:
            return HTMLResponse(page("Cannot save", f"<h1>Cannot save</h1><p>{_esc(exc)}</p>"),
                                status_code=400)
        return RedirectResponse(f"/events/{event_id}" if action == "reject" else "/",
                                status_code=303)

    @app.post("/events/{event_id}/second-review")
    async def second_review(request: Request, event_id: int, csrf: str = Form(""),  # noqa: B008
                            labels: str = Form("")):  # noqa: B008
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        token = request.cookies.get(SESSION_COOKIE, "")
        if not check_origin(request) or not web.check_csrf(token, csrf):
            return HTMLResponse(page("Forbidden", "<h1>Forbidden</h1>"), status_code=403)
        if _hidden_restricted(user, event_id):
            return HTMLResponse(
                page("Cannot save",
                     "<h1>Cannot save</h1><p>This event contains restricted "
                     "(person/vehicle) imagery that your role may not view, so you cannot "
                     "second-review it: that would be a blind label. Skip it so it is "
                     "routed to a role that may view it.</p>"),
                status_code=400)
        chosen = [x.strip() for x in labels.split(",") if x.strip()]
        if not chosen:
            return HTMLResponse(page("Cannot save", "<h1>Cannot save</h1>"
                                     "<p>Enter at least one label.</p>"), status_code=400)
        from vanam.second_review import record_second_review
        try:
            agrees = record_second_review(web.project, event_id, user_id=user["id"],
                                          labels=chosen)
        except ReviewError as exc:
            return HTMLResponse(page("Cannot save", f"<h1>Cannot save</h1><p>{_esc(exc)}</p>"),
                                status_code=400)
        outcome = ("Agreement with the primary label is recorded."
                   if agrees else
                   "Disagreement is recorded: the primary action is invalidated for future "
                   "exports. The event is not re-labelled automatically.")
        return HTMLResponse(
            page("Second review recorded",
                 f"<h1>Second review recorded</h1><p>{outcome}</p>"
                 f"<p><a href='/events/{event_id}'>Back to event</a> | "
                 "<a href='/'>Queue</a></p>"))

    @app.post("/events/{event_id}/undo")
    async def undo(request: Request, event_id: int, csrf: str = Form("")):
        user = require_user(request)
        if not isinstance(user, sqlite3.Row):
            return user
        token = request.cookies.get(SESSION_COOKIE, "")
        if not check_origin(request) or not web.check_csrf(token, csrf):
            return HTMLResponse(page("Forbidden", "<h1>Forbidden</h1>"), status_code=403)
        try:
            undo_last(web.project, event_id, user_id=user["id"], actor=f"web:{user['name']}")
        except ReviewError as exc:
            return HTMLResponse(page("Cannot undo", f"<h1>Cannot undo</h1><p>{_esc(exc)}</p>"),
                                status_code=400)
        return RedirectResponse("/", status_code=303)

    return app
