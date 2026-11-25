"""FastAPI cloud application for Antigravity Deriv Sniper (Vercel Hobby + Telegram)."""

from __future__ import annotations

import html
import json
import os
import secrets
import time
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.chart_renderer import render_chart_png
from app.storage import CloudStateStore
from scripts.journal import fmt_num, fmt_signed
from scripts.scan_14_deriv import (
    ALERT_COOLDOWN_S,
    EXTENSION_MAX_ATR,
    TARGET_RISK_USD,
    fetch_all_market_data,
    get_mt5_asset_meta,
    is_signal_in_cooldown,
    load_verified_deriv_watchlist,
    make_alert_key,
    prepare_chart_bundle,
    run_once_async,
)

app = FastAPI(title="Antigravity Deriv Sniper Cloud", version="3.0.0")
store = CloudStateStore()

SYMBOL_ALIASES = {
    "V5": "1HZ5V",
    "V5_1S": "1HZ5V",
    "V51S": "1HZ5V",
    "V10": "R_10",
    "V10_2S": "R_10",
    "V102S": "R_10",
    "V10_1S": "1HZ10V",
    "V101S": "1HZ10V",
    "V15": "1HZ15V",
    "V15_1S": "1HZ15V",
    "V151S": "1HZ15V",
    "V25": "R_25",
    "V25_2S": "R_25",
    "V252S": "R_25",
    "V30": "1HZ30V",
    "V30_1S": "1HZ30V",
    "V301S": "1HZ30V",
    "V50": "R_50",
    "V50_2S": "R_50",
    "V502S": "R_50",
    "V50_1S": "1HZ50V",
    "V501S": "1HZ50V",
    "V75": "R_75",
    "V75_2S": "R_75",
    "V752S": "R_75",
    "V75_1S": "1HZ75V",
    "V751S": "1HZ75V",
    "V100": "R_100",
    "V100_2S": "R_100",
    "V1002S": "R_100",
    "V150": "1HZ150V",
    "V150_1S": "1HZ150V",
    "V1501S": "1HZ150V",
    "V250": "1HZ250V",
    "V250_1S": "1HZ250V",
    "V2501S": "1HZ250V",
    "STEP": "STEP_INDEX",
    "J10": "JD10",
    "J75": "JD75",
    "J100": "JD100",
}


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def tv_chart_url(symbol: str) -> str:
    chart_id = _env("TRADINGVIEW_CHART_ID", "").strip("/")
    base = f"https://www.tradingview.com/chart/{chart_id}/" if chart_id else "https://www.tradingview.com/chart/"
    return f"{base}?symbol={quote(symbol, safe='')}&interval=5"


def _base_app_url(request: Request | None = None) -> str:
    prod_host = _env("VERCEL_PROJECT_PRODUCTION_URL") or _env("VERCEL_URL")
    if prod_host:
        return prod_host if prod_host.startswith("http") else f"https://{prod_host}"
    if request is not None:
        return str(request.base_url).rstrip("/")
    return "https://antigravity-deriv-sniper.vercel.app"


def _resolve_watchlist_item(query: str, watchlist: list[dict[str, Any]]) -> dict[str, Any] | None:
    q = query.strip().upper()
    q = SYMBOL_ALIASES.get(q, q)
    for item in watchlist:
        if q in (str(item.get("deriv_code", "")).upper(), str(item.get("symbol", "")).upper()):
            return item
    for item in watchlist:
        if q in str(item.get("name", "")).upper() or q in str(item.get("symbol", "")).upper():
            return item
    return None


def _check_cron_auth(key: str | None, authorization: str | None) -> None:
    expected = _env("CRON_SECRET")
    if not expected:
        raise HTTPException(status_code=503, detail="CRON_SECRET non configure sur le serveur")
    token = (key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


async def send_telegram_message(
    chat_id: str | int,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    token = _env("TELEGRAM_BOT_TOKEN")
    if not token:
        return False
    payload: dict[str, Any] = {
        "chat_id": str(chat_id),
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload)
        resp.raise_for_status()
        return bool(resp.json().get("ok"))


async def send_telegram_photo(
    chat_id: str | int,
    photo_bytes: bytes,
    caption: str = "",
    filename: str = "chart.png",
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    token = _env("TELEGRAM_BOT_TOKEN")
    if not token:
        return False
    data: dict[str, Any] = {
        "chat_id": str(chat_id),
        "caption": caption[:1024],
        "parse_mode": "HTML",
    }
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)

    async with httpx.AsyncClient(timeout=18.0) as client:
        resp = await client.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            data=data,
            files={"photo": (filename, photo_bytes, "image/png")},
        )
        resp.raise_for_status()
        return bool(resp.json().get("ok"))


def _format_runner_line(row: dict[str, Any]) -> str:
    """Format the bonus Zone Runner line when open sky and strong ADX conditions hold."""
    if not row.get("runner_ok") or row.get("tp3_est") is None or row.get("tp4_est") is None:
        return ""
    return (
        f"🚀 <b>Zone Runner (Ciel ouvert, ADX {row.get('adx')}) :</b>\n"
        f"• <b>TP3 (3.5R) :</b> <code>{row.get('tp3_est')}</code> | "
        f"<b>TP4 (5.0R) :</b> <code>{row.get('tp4_est')}</code> "
        f"<i>(SL à +2.0R dès TP1)</i>\n"
    )


def _compute_max_entry_limit(row: dict[str, Any]) -> str | None:
    """Compute the anti-chase limit price (Entry +/- 0.40 * ATR15) so the user knows the exact max price to click."""
    entry = row.get("entry_est")
    atr = row.get("atr15")
    sl = row.get("sl_est")
    prec = int(row.get("precision", 2) or 2)
    if entry is None:
        return None
    entry_f = float(entry)
    is_buy = "SELL" not in str(row.get("status", "")) and str(row.get("bias", "BUY")) != "SELL"
    if atr is not None and float(atr) > 0:
        delta = 0.40 * float(atr)
    elif sl is not None:
        delta = 0.20 * abs(entry_f - float(sl))
    else:
        return None
    limit_p = entry_f + delta if is_buy else entry_f - delta
    return f"{limit_p:.{prec}f}"


def _format_mt5_identity(row: dict[str, Any]) -> tuple[str, str]:
    """Return `(badge_tag, mt5_line)` so 2s vs 1s indices (e.g. V75 2s vs V75 1s) are never confused on MT5."""
    mt5 = get_mt5_asset_meta(row)
    mt5_name = html.escape(str(row.get("mt5_name") or mt5["mt5_name"] or row.get("name", "")))
    code = html.escape(str(row.get("deriv_code", "")))
    tick_badge = str(row.get("tick_badge") or mt5["tick_badge"] or "").strip()
    twin_warn = str(row.get("twin_warning") or mt5["twin_warning"] or "").strip()
    badge_tag = f"[{tick_badge}]" if tick_badge else ""
    if "PAS" in twin_warn:
        mt5_line = (
            f"• 🏷️ <b>MT5 :</b> <code>{mt5_name}</code> "
            f"<b>({html.escape(twin_warn)})</b> [<code>{code}</code>]\n"
        )
    elif twin_warn:
        mt5_line = (
            f"• 🏷️ <b>MT5 :</b> <code>{mt5_name}</code> "
            f"<i>({html.escape(twin_warn)})</i> [<code>{code}</code>]\n"
        )
    else:
        mt5_line = f"• 🏷️ <b>MT5 :</b> <code>{mt5_name}</code> [<code>{code}</code>]\n"
    return badge_tag, mt5_line


def _format_signal_ticket(row: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    raw_status = str(row.get("status", "A+_BUY"))
    tier = html.escape(raw_status)
    is_buy = "SELL" not in raw_status and str(row.get("bias", "BUY")) != "SELL"
    side_header = "🟢 <b>ACHAT (BUY)" if is_buy else "🔴 <b>VENTE (SELL)"
    name = html.escape(str(row.get("name", "")))
    badge_tag, mt5_line = _format_mt5_identity(row)
    badge_sp = f" {html.escape(badge_tag)}" if badge_tag else ""
    bar_utc = html.escape(str(row.get("closed_bar_utc", "N/D")))
    ext = row.get("extension_atr")
    ext_txt = f"{ext:+.2f} ATR" if ext is not None else "0.00 ATR"
    kumo = html.escape(str(row.get("kumo_state", "N/D")))
    trig = html.escape(str(row.get("trigger_kind", "N/D")))

    lot_sugg = row.get("suggested_lot_2usd")
    est_risk = row.get("est_risk_at_suggested_lot")
    min_risk = row.get("min_lot_risk_usd")
    if lot_sugg is not None and est_risk is not None and min_risk is not None:
        lot_line = (
            f"• 📦 <b>Lot conseillé (${TARGET_RISK_USD:.2f}) :</b> <code>{lot_sugg}</code> "
            f"<i>(Risque ≈ ${est_risk:.2f})</i>\n"
        )
    else:
        lot_line = ""
    min_risk_warn = (
        f"⚠️ <i>Lot min Deriv ~${float(min_risk):.2f} (&gt;$3.50, plafond $6.00).</i>\n"
        if min_risk is not None and float(min_risk) > 3.50
        else ""
    )

    limit_txt = _compute_max_entry_limit(row)
    limit_label = "ne pas acheter au-dessus" if is_buy else "ne pas vendre en-dessous"
    limit_line = (
        f"• 🚦 <b>Prix limite max :</b> <code>{limit_txt}</code> <i>({limit_label})</i>\n"
        if limit_txt is not None
        else ""
    )

    ext_warn_line = (
        f"⚠️ <b>Prix déjà avancé ({ext_txt}) :</b> attends un repli sous <code>{limit_txt or row.get('entry_est')}</code>.\n"
        if row.get("is_extended")
        else ""
    )

    runner_line = _format_runner_line(row)
    spread_warn = (
        "⚠️ <i>Spread min ~0.84% sur 250(1s) — vérifie l'écart avant d'entrer.</i>\n"
        if str(row.get("deriv_code", "")).upper() == "1HZ250V"
        else ""
    )

    msg = (
        f"{side_header} — {name}{badge_sp}</b>\n"
        f"🏆 <b>Signal : {tier} ({row.get('score', 0)}/100)</b> • <code>5m</code> ({bar_utc})\n\n"
        f"📋 <b>ORDRES MT5 (1 tap pour copier) :</b>\n"
        f"{mt5_line}"
        f"{lot_line}"
        f"• 🎯 <b>Entrée :</b> <code>{row.get('entry_est')}</code> <i>(Live : {row.get('live_price')}, {ext_txt})</i>\n"
        f"{limit_line}"
        f"• 🛑 <b>Stop Loss (SL) :</b> <code>{row.get('sl_est')}</code>\n"
        f"• 💰 <b>TP1 (2.0R) :</b> <code>{row.get('tp1_est')}</code>\n"
        f"• 🎯 <b>TP2 (2.5R) :</b> <code>{row.get('tp2_est')}</code>\n"
        f"{runner_line}"
        f"{min_risk_warn}"
        f"{ext_warn_line}"
        f"{spread_warn}\n"
        f"⚙️ <i>{trig} • {kumo} • ADX {row.get('adx')} • RSI 1h {row.get('rsi_1h')} • R:R {row.get('rr_struct')}</i>"
    )
    markup = {
        "inline_keyboard": [[{"text": f"📈 Ouvrir {row.get('deriv_code')}{badge_sp} sur TradingView", "url": tv_chart_url(row["symbol"])}]]
    }
    return msg, markup


def _format_radar_summary(payload: dict[str, Any], header_label: str | None = None) -> str:
    results = payload.get("results", [])
    total = int(payload.get("total_symbols") or len(results) or 17)
    title = header_label or f"RADAR CLOUD {total} INDICES DERIV"
    lines = [
        f"🛰️ <b>{html.escape(title)}</b>",
        f"🕒 {html.escape(str(payload.get('scan_utc')))} | {payload.get('symbols_fetched')}/{total} en {payload.get('elapsed_s')}s",
        f"🟢 A+: <b>{payload.get('a_plus_count', 0)}</b> | 🔵 B+: <b>{payload.get('b_plus_count', 0)}</b> | 🟡 Pullback: <b>{payload.get('pullback_count', 0)}</b> | 👀 Watch: <b>{payload.get('watch_count', 0)}</b>",
        "",
    ]
    emoji_map = {
        "A+_BUY": "🟢",
        "A+_SELL": "🟢",
        "B+_BUY": "🔵",
        "B+_SELL": "🔵",
        "PULLBACK": "🟡",
        "WATCH": "👀",
        "NO-TRADE": "⚪",
    }
    for r in results[:20]:
        st = str(r.get("status", "NO-TRADE"))
        em = emoji_map.get(st, "⚪")
        code = html.escape(str(r.get("deriv_code", "")))
        tb = str(r.get("tick_badge") or get_mt5_asset_meta(r).get("tick_badge") or "")
        tb_txt = f" [{html.escape(tb)}]" if tb else ""
        adx = f"{r['adx']:.1f}" if r.get("adx") is not None else "N/D"
        rsi = f"{r['rsi_1h']:.0f}" if r.get("rsi_1h") is not None else "N/D"
        rr = f"{r['rr_struct']:.1f}" if r.get("rr_struct") is not None else "N/D"
        note = html.escape(str(r.get("pre_stage_watch") or r.get("note") or ""))[:95]
        live_p = r.get("live_price") if r.get("live_price") is not None else "N/D"
        closed_p = r.get("closed_price") if r.get("closed_price") is not None else "N/D"
        lines.append(
            f"{em} <b>{st}</b> <code>{code}</code>{tb_txt} ({r.get('score')}) | Live <code>{live_p}</code> (Fermé <code>{closed_p}</code>) | ADX {adx} | RSI1h {rsi} | R:R {rr}"
        )
        if st in ("A+_BUY", "A+_SELL", "B+_BUY", "B+_SELL", "PULLBACK") and note:
            lines.append(f"   ↳ <i>{note}</i>")
    return "\n".join(lines)


def _format_reward_paliers(equity_usd: float, initial_capital_usd: float = 30.0) -> str:
    """Format Prop-Firm reward milestone ladder dynamically for $30 (or legacy $10) base capital."""
    if initial_capital_usd >= 25.0:
        tiers = (50.0, 75.0, 100.0, 150.0)
        base_cap = initial_capital_usd
    else:
        tiers = (20.0, 40.0, 60.0, 100.0)
        base_cap = 10.0
    unlocked = [t for t in tiers if equity_usd >= t]
    badges = " · ".join(f"{'✅' if equity_usd >= t else '🔒'}${int(t)}" for t in tiers)
    next_tier = next((t for t in tiers if equity_usd < t), None)
    if next_tier is None:
        return f"🏆 <b>Paliers :</b> {badges} (Tous débloqués !)"
    prev_tier = unlocked[-1] if unlocked else base_cap
    span = max(next_tier - prev_tier, 1.0)
    pct = max(0, min(100, int(round(((equity_usd - prev_tier) / span) * 100))))
    rem_usd = max(next_tier - equity_usd, 0.0)
    unit_r = max(TARGET_RISK_USD if initial_capital_usd >= 25.0 else 2.0, 0.1)
    rem_r = rem_usd / unit_r
    return (
        f"🏆 <b>Paliers :</b> {badges}\n"
        f"🎯 <b>Prochain objectif (${int(next_tier)}) :</b> <code>{pct}%</code> "
        f"(reste <code>${rem_usd:.2f}</code> / <code>{rem_r:.1f}R</code>)"
    )


def _format_stats_message(s: dict[str, Any]) -> str:
    pf = s["profit_factor"] if isinstance(s["profit_factor"], str) else fmt_num(s["profit_factor"], 2)
    eq_f = float(s.get("equity_usd") or 0.0)
    inferred_init = eq_f - float(s.get("net_pnl_usd") or 0.0)
    init_cap = float(s.get("initial_capital_usd") or (inferred_init if inferred_init > 0 else 30.0))
    unit_r = float(s.get("risk_per_trade_usd") or TARGET_RISK_USD)
    paliers_line = _format_reward_paliers(eq_f, initial_capital_usd=init_cap)
    lines = [
        f"💼 <b>{html.escape(str(s['account_name']))}</b>",
        f"💰 <b>Equity :</b> <code>${s['equity_usd']:.2f}</code> ({fmt_signed(s['net_pnl_usd'], 2, '$')} / {fmt_signed(s['cum_r'], 2, '', 'R')})",
        f"{paliers_line}",
        f"🎯 <b>Balles ${unit_r:.2f} (1R) :</b> <code>{s['bullets_left']}</code> | 🛡️ <b>Garde-fou :</b> <b>{s['guardrail_status']}</b>",
        f"📊 <b>Trades :</b> {s['closed_count']} clos ({s['wins']}W / {s['losses']}L / {s['be']}BE) | {s['open_trades_count']} ouvert(s)",
        f"📈 <b>WinRate :</b> {fmt_num(s['win_rate'], 1, '', '%')} | <b>PF :</b> {pf} | <b>Exp :</b> {fmt_signed(s['expectancy_r'], 2, '', 'R')}",
    ]
    open_list = s.get("open_trades", [])
    if open_list:
        lines.append("\n📂 <b>Positions ouvertes :</b>")
        for t in open_list[-5:]:
            lines.append(
                f"• <code>{html.escape(t['trade_id'])}</code> {html.escape(t['symbol'])} {t['direction']} @ <code>{t['entry_price']}</code> (SL <code>{t['sl_price']}</code>)"
            )
    for w in s.get("warnings", []):
        lines.append(f"⚠️ {html.escape(w)}")
    return "\n".join(lines)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "antigravity-deriv-sniper",
        "version": "v3.0-cloud",
        "blob_configured": store.has_blob,
    }


@app.get("/api/live")
async def api_live() -> dict[str, Any]:
    watchlist = load_verified_deriv_watchlist()
    payload = await run_once_async(watchlist, persist=False)
    stats = await store.get_stats()
    for r in payload["results"]:
        r["tv_url"] = tv_chart_url(r["symbol"])
    return {
        "scan": payload,
        "journal": {
            "equity_usd": stats["equity_usd"],
            "bullets_left": stats["bullets_left"],
            "guardrail_status": stats["guardrail_status"],
            "closed_count": stats["closed_count"],
            "open_trades_count": stats["open_trades_count"],
            "cum_r": stats["cum_r"],
            "win_rate": stats["win_rate"],
        },
    }


@app.get("/api/chart.png")
async def api_chart_png(symbol: str = Query(..., description="Deriv code ou symbole TradingView")) -> Response:
    watchlist = load_verified_deriv_watchlist()
    item = _resolve_watchlist_item(symbol, watchlist)
    if not item:
        raise HTTPException(status_code=404, detail=f"Indice inconnu: {symbol}")
    raw = await fetch_all_market_data([item])
    bundle = prepare_chart_bundle(item, raw.get((item["symbol"], "5"), []), raw.get((item["symbol"], "60"), []))
    png_bytes = render_chart_png(bundle)
    return Response(content=png_bytes, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.api_route("/api/antigravity-signal", methods=["GET", "POST"])
async def api_antigravity_signal(
    symbol: str = Query(..., description="Code Deriv ou symbole TradingView"),
    verdict: str = Query(default="VALIDE_VISUEL", description="VALIDE_VISUEL | DETECTE | REJETE_VISUEL | INFO"),
    comment: str = Query(default="", description="Analyse de l'agent Antigravity depuis le chat"),
    tier: str | None = Query(default=None, description="Statut verrouillé du signal (ex: A+_BUY)"),
    entry: float | None = Query(default=None, description="Prix d'entrée verrouillé du signal"),
    sl: float | None = Query(default=None, description="SL verrouillé du signal"),
    tp1: float | None = Query(default=None, description="TP1 verrouillé du signal"),
    tp2: float | None = Query(default=None, description="TP2 verrouillé du signal"),
    tp3: float | None = Query(default=None, description="TP3 Runner verrouillé"),
    tp4: float | None = Query(default=None, description="TP4 Runner verrouillé"),
    runner: int | None = Query(default=None, description="1 si Mode Runner actif, 0 sinon"),
    key: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    """Push an Antigravity Chat Agent verified signal + PNG chart directly to Telegram with locked MT5 levels."""
    _check_cron_auth(key, authorization)
    watchlist = load_verified_deriv_watchlist()
    item = _resolve_watchlist_item(symbol, watchlist)
    if not item:
        raise HTTPException(status_code=404, detail=f"Indice inconnu: {symbol}")

    chat_id = _env("TELEGRAM_CHAT_ID")
    if not chat_id:
        raise HTTPException(status_code=503, detail="TELEGRAM_CHAT_ID non configure")

    raw = await fetch_all_market_data([item])
    bundle = prepare_chart_bundle(item, raw.get((item["symbol"], "5"), []), raw.get((item["symbol"], "60"), []))
    r = bundle["analysis"]
    v_up = verdict.upper()

    # Lock original signal levels so VALIDE_VISUEL never shifts prices or loses the green/red TP/SL box on the PNG
    if tier:
        r["status"] = tier
    elif v_up in ("VALIDE_VISUEL", "DETECTE") and not str(r.get("status", "")).startswith(("A+", "B+")):
        r["status"] = f"A+_{r.get('bias', 'BUY')}"
        r["score"] = max(int(r.get("score") or 90), 90)
    if entry is not None:
        r["entry_est"] = entry
    if sl is not None:
        r["sl_est"] = sl
    if tp1 is not None:
        r["tp1_est"] = tp1
    if tp2 is not None:
        r["tp2_est"] = tp2
    if tp3 is not None:
        r["tp3_est"] = tp3
    if tp4 is not None:
        r["tp4_est"] = tp4
    if runner is not None:
        r["runner_ok"] = bool(runner == 1)
    if entry is not None and sl is not None:
        from scripts.scan_14_deriv import compute_lot_risk

        lot_info = compute_lot_risk(item, float(entry), float(sl))
        r.update(lot_info)
        sugg_l = lot_info.get("suggested_lot_2usd")
        est_r = lot_info.get("est_risk_at_suggested_lot")
        r["pre_stage_watch"] = ""
        if sugg_l is not None and est_r is not None:
            r["note"] = f"Niveaux verrouilles ({r.get('status')}) | Lot ${TARGET_RISK_USD:.2f}: {sugg_l} (~${est_r:.2f})"
        else:
            r["note"] = f"Niveaux verrouilles ({r.get('status')})"

    png_bytes = render_chart_png(bundle)

    is_buy = "SELL" not in str(r.get("status", "")) and str(r.get("bias", "BUY")) != "SELL"
    side_word = "🟢 ACHAT (BUY)" if is_buy else "🔴 VENTE (SELL)"
    badge_tag, mt5_line = _format_mt5_identity(r)
    badge_sp = f" {html.escape(badge_tag)}" if badge_tag else ""
    lot_sugg = r.get("suggested_lot_2usd")
    est_risk = r.get("est_risk_at_suggested_lot")
    lot_line = (
        f"• 📦 <b>Lot conseillé (${TARGET_RISK_USD:.2f}) :</b> <code>{lot_sugg}</code> <i>(Risque ≈ ${est_risk:.2f})</i>\n"
        if None not in (lot_sugg, est_risk)
        else ""
    )
    limit_txt = _compute_max_entry_limit(r)
    limit_label = "ne pas acheter au-dessus" if is_buy else "ne pas vendre en-dessous"
    limit_line = (
        f"• 🚦 <b>Prix limite max :</b> <code>{limit_txt}</code> <i>({limit_label})</i>\n"
        if limit_txt is not None
        else ""
    )
    runner_line = _format_runner_line(r)

    if v_up.startswith("REJET"):
        base_caption = (
            f"🧠 <b>NOTIFICATION DIRECTE D'ANTIGRAVITY (DU CHAT)</b>\n"
            f"⛔ <b>SIGNAL ANNULÉ — NE PAS PRENDRE SUR MT5</b>\n\n"
            f"📌 <b>{html.escape(str(r['name']))}{badge_sp}</b>\n"
            f"{mt5_line}"
            f"• <b>Prix au signal :</b> <code>{r.get('entry_est')}</code> <i>(Live : {r.get('live_price')})</i>\n"
            f"• <b>Moteur :</b> {html.escape(str(r.get('kumo_state')))} | ADX <code>{r.get('adx')}</code> | RSI 1h <code>{r.get('rsi_1h')}</code>"
        )
        note_prefix = "\n\n🚫 <b>Raison du rejet :</b>\n<i>"
    elif v_up == "DETECTE":
        base_caption = (
            f"🧠 <b>NOTIFICATION DIRECTE D'ANTIGRAVITY (DU CHAT)</b>\n"
            f"🛰️ <b>1/2 — SIGNAL DÉTECTÉ (PRÉPARE MT5, VÉRIF EN COURS...)</b>\n\n"
            f"<b>{side_word} — {html.escape(str(r['name']))}{badge_sp}</b>\n"
            f"🏆 <b>{html.escape(str(r['status']))} ({r['score']}/100)</b> • <code>5m</code> ({html.escape(str(r.get('closed_bar_utc', 'N/D')))})\n\n"
            f"📋 <b>ORDRES MT5 À PRÉPARER :</b>\n"
            f"{mt5_line}"
            f"{lot_line}"
            f"• 🎯 <b>Entrée :</b> <code>{r.get('entry_est')}</code> <i>(Live : {r.get('live_price')})</i>\n"
            f"{limit_line}"
            f"• 🛑 <b>Stop Loss (SL) :</b> <code>{r.get('sl_est')}</code>\n"
            f"• 💰 <b>TP1 (2.0R) :</b> <code>{r.get('tp1_est')}</code>\n"
            f"• 🎯 <b>TP2 (2.5R) :</b> <code>{r.get('tp2_est')}</code>\n"
            f"{runner_line}"
            f"⚙️ <i>{html.escape(str(r.get('kumo_state')))} • ADX {r.get('adx')} • RSI 1h {r.get('rsi_1h')} • R:R {r.get('rr_struct')}</i>"
        )
        note_prefix = "\n⏳ <b>Statut :</b> <i>"
    else:
        v_header = (
            "✅ <b>2/2 — FEU VERT VISUEL ANTIGRAVITY (TU PEUX EXÉCUTER)</b>"
            if v_up == "VALIDE_VISUEL"
            else f"🧠 <b>ANALYSE EN DIRECT D'ANTIGRAVITY ({html.escape(verdict)})</b>"
        )
        base_caption = (
            f"🧠 <b>NOTIFICATION DIRECTE D'ANTIGRAVITY (DU CHAT)</b>\n"
            f"{v_header}\n\n"
            f"<b>{side_word} — {html.escape(str(r['name']))}{badge_sp}</b>\n"
            f"🏆 <b>{html.escape(str(r['status']))} ({r['score']}/100)</b>\n\n"
            f"📋 <b>ORDRES MT5 (1 tap pour copier) :</b>\n"
            f"{mt5_line}"
            f"{lot_line}"
            f"• 🎯 <b>Entrée :</b> <code>{r.get('entry_est')}</code> <i>(Live : {r.get('live_price')})</i>\n"
            f"{limit_line}"
            f"• 🛑 <b>Stop Loss (SL) :</b> <code>{r.get('sl_est')}</code>\n"
            f"• 💰 <b>TP1 (2.0R) :</b> <code>{r.get('tp1_est')}</code>\n"
            f"• 🎯 <b>TP2 (2.5R) :</b> <code>{r.get('tp2_est')}</code>\n"
            f"{runner_line}"
            f"⚙️ <i>{html.escape(str(r.get('kumo_state')))} • ADX {r.get('adx')} • RSI 1h {r.get('rsi_1h')} • R:R {r.get('rr_struct')}</i>"
        )
        note_prefix = "\n\n💬 <b>Contrôle TradingView :</b> <i>"

    if comment.strip():
        note_suffix = "</i>\n"
        max_escaped = max(0, 1024 - len(base_caption) - len(note_prefix) - len(note_suffix))
        raw_c = comment.strip()
        escaped_comment = html.escape(raw_c)
        if len(escaped_comment) > max_escaped and max_escaped > 3:
            lo, hi = 0, len(raw_c)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if len(html.escape(raw_c[:mid]) + "…") <= max_escaped:
                    lo = mid
                else:
                    hi = mid - 1
            escaped_comment = html.escape(raw_c[:lo].rstrip()) + "…"
        caption = f"{base_caption}{note_prefix}{escaped_comment}{note_suffix}" if max_escaped > 0 else base_caption[:1024]
    else:
        caption = f"{base_caption}\n"[:1024]
    markup = {
        "inline_keyboard": [[{"text": f"📈 Ouvrir {r['deriv_code']} sur TradingView", "url": tv_chart_url(r["symbol"])}]]
    }

    sent_photo = False
    try:
        sent_photo = await send_telegram_photo(
            chat_id,
            png_bytes,
            caption=caption,
            filename=f"ANTIGRAVITY_{r['deriv_code']}_5m.png",
            reply_markup=markup,
        )
    except Exception:
        sent_photo = False

    sent_text = False
    if not sent_photo:
        try:
            sent_text = await send_telegram_message(chat_id, caption, reply_markup=markup)
        except Exception:
            sent_text = False

    return JSONResponse(
        {
            "ok": bool(sent_photo or sent_text),
            "source": "antigravity-chat-agent",
            "verdict": verdict.upper(),
            "symbol": r["symbol"],
            "deriv_code": r["deriv_code"],
            "status": r["status"],
            "score": r["score"],
            "sent_photo": sent_photo,
            "sent_text": sent_text,
        }
    )


@app.get("/api/scan")
async def api_scan(
    key: str | None = Query(default=None),
    force_test: int = Query(default=0),
    force_chart: int = Query(default=0),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    _check_cron_auth(key, authorization)
    watchlist = load_verified_deriv_watchlist()
    payload = await run_once_async(watchlist, persist=False, return_raw=True)
    raw_data = payload.pop("_raw_data", {})
    by_symbol = {item["symbol"]: item for item in watchlist}
    chat_id = _env("TELEGRAM_CHAT_ID")
    now_ts = time.time()
    alerts_sent: list[dict[str, Any]] = []
    telegram_test_sent = False
    telegram_chart_sent = False

    if force_test == 1 and chat_id:
        report = _format_radar_summary(payload, header_label="TEST LIVE VERCEL → TELEGRAM OK ✅")
        top_item = payload["results"][0] if payload["results"] else None
        markup = (
            {"inline_keyboard": [[{"text": f"📈 Voir {top_item['deriv_code']} sur TradingView", "url": tv_chart_url(top_item["symbol"])}]]}
            if top_item
            else None
        )
        telegram_test_sent = await send_telegram_message(chat_id, report, reply_markup=markup)

    if force_chart == 1 and chat_id and payload["results"]:
        top_row = payload["results"][0]
        item = by_symbol.get(top_row["symbol"])
        if item:
            bundle = prepare_chart_bundle(item, raw_data.get((item["symbol"], "5"), []), raw_data.get((item["symbol"], "60"), []))
            png_bytes = render_chart_png(bundle)
            caption, markup = _format_chart_card(bundle["analysis"], title_prefix="🖼️ CAPTURE LIVE CLOUD")
            telegram_chart_sent = await send_telegram_photo(
                chat_id, png_bytes, caption=caption, filename=f"{top_row['deriv_code']}_5m.png", reply_markup=markup
            )

    fresh_candidates = [
        h
        for h in payload["actionable"]
        if str(h.get("status", "")).startswith("A+")
        and (h.get("extension_atr") is None or float(h["extension_atr"]) <= EXTENSION_MAX_ATR)
        and h.get("risk_ok_2usd") is not False
        and h.get("closed_bar_ts") is not None
        and (now_ts - float(h["closed_bar_ts"])) < 600.0
    ]

    # Economy guard: ONLY touch Vercel Blob if there is an actual fresh non-extended A+ candidate.
    if fresh_candidates and chat_id:
        sent_keys = await store.load_alerts()
        new_keys_added = False

        for hit in fresh_candidates:
            hit_dir = "SELL" if "SELL" in str(hit.get("status", "")) or str(hit.get("bias")) == "SELL" else "BUY"
            if is_signal_in_cooldown(sent_keys, str(hit["symbol"]), hit_dir, float(hit["closed_bar_ts"]), ALERT_COOLDOWN_S):
                continue
            msg, markup = _format_signal_ticket(hit)
            ok = False
            item = by_symbol.get(hit["symbol"])
            if item and raw_data:
                try:
                    bundle = prepare_chart_bundle(
                        item, raw_data.get((item["symbol"], "5"), []), raw_data.get((item["symbol"], "60"), [])
                    )
                    png_bytes = render_chart_png(bundle)
                    ok = await send_telegram_photo(
                        chat_id,
                        png_bytes,
                        caption=msg,
                        filename=f"{hit['deriv_code']}_{hit['status']}.png",
                        reply_markup=markup,
                    )
                except Exception:
                    ok = False
            if not ok:
                ok = await send_telegram_message(chat_id, msg, reply_markup=markup)
            if ok:
                sent_keys.append(make_alert_key(str(hit["symbol"]), float(hit["closed_bar_ts"]), hit_dir))
                new_keys_added = True
                alerts_sent.append(
                    {"symbol": hit["symbol"], "status": hit["status"], "entry": hit["entry_est"], "bar": hit["closed_bar_utc"]}
                )

        if new_keys_added:
            await store.save_alerts(sent_keys)

    top_row = payload["results"][0] if payload["results"] else {}
    return JSONResponse(
        {
            "ok": True,
            "scan_utc": payload["scan_utc"],
            "elapsed_s": payload["elapsed_s"],
            "symbols_fetched": payload["symbols_fetched"],
            "a_plus_count": payload["a_plus_count"],
            "b_plus_count": payload["b_plus_count"],
            "pullback_count": payload["pullback_count"],
            "alerts_sent": alerts_sent,
            "telegram_test_sent": telegram_test_sent,
            "telegram_chart_sent": telegram_chart_sent,
            "top": {
                "deriv_code": top_row.get("deriv_code"),
                "status": top_row.get("status"),
                "score": top_row.get("score"),
            },
        }
    )


def _format_chart_card(r: dict[str, Any], title_prefix: str = "📊") -> tuple[str, dict[str, Any]]:
    """Format concise <=1024-char Telegram photo caption + TradingView link button."""
    if str(r.get("status", "")).startswith(("A+", "B+")):
        return _format_signal_ticket(r)
    min_risk = r.get("min_lot_risk_usd")
    lot_sugg = r.get("suggested_lot_2usd")
    risk_txt = (
        f"• <b>Lot ${TARGET_RISK_USD:.2f} :</b> <code>{lot_sugg}</code> | <b>Risque lot min :</b> <code>${min_risk:.2f}</code>\n"
        if min_risk is not None and lot_sugg is not None
        else ""
    )
    badge_tag, mt5_line = _format_mt5_identity(r)
    badge_sp = f" {html.escape(badge_tag)}" if badge_tag else ""
    msg = (
        f"{html.escape(title_prefix)} <b>{html.escape(str(r['name']))}{badge_sp}</b>\n"
        f"{mt5_line}"
        f"• <b>Statut :</b> <b>{html.escape(str(r['status']))}</b> ({r['score']}/100)\n"
        f"• <b>Prix Live :</b> <code>{r.get('live_price')}</code> | <b>Fermé ({html.escape(str(r.get('closed_bar_utc', 'N/D')))}):</b> <code>{r.get('closed_price')}</code>\n"
        f"• <b>Nuage :</b> {html.escape(str(r.get('kumo_state')))} | Tenkan <code>{r.get('tenkan')}</code> | Kijun <code>{r.get('kijun')}</code>\n"
        f"• <b>ADX :</b> <code>{r.get('adx')}</code> | <b>RSI 1h :</b> <code>{r.get('rsi_1h')}</code> | <b>R:R :</b> <code>{r.get('rr_struct')}</code>\n"
        f"• <b>SL est. :</b> <code>{r.get('sl_est')}</code> | <b>TP1 :</b> <code>{r.get('tp1_est')}</code> | <b>TP2 :</b> <code>{r.get('tp2_est')}</code>\n"
        f"{risk_txt}"
        f"• <b>Diagnostic :</b> <i>{html.escape(str(r.get('pre_stage_watch') or r.get('note') or ''))}</i>"
    )
    markup = {"inline_keyboard": [[{"text": f"📈 Ouvrir {r['deriv_code']}{badge_sp} sur TradingView", "url": tv_chart_url(r["symbol"])}]]}
    return msg[:1024], markup


async def _handle_telegram_command(chat_id: str, text: str, app_url: str) -> tuple[str, dict[str, Any] | None]:
    parts = text.strip().split()
    cmd = parts[0].split("@")[0].lower() if parts else "/start"
    args = parts[1:]
    watchlist = load_verified_deriv_watchlist()

    total_wl = len(watchlist)
    if cmd == "/start":
        msg = (
            "🤖 <b>Antigravity Deriv Sniper — Mode Cloud 24h/24</b>\n\n"
            f"Système actif sur <b>{total_wl} indices Deriv</b> (<code>SMC V2.1 + Ichimoku 5m/1h</code>, mémoire 50h).\n\n"
            "📌 <b>Commandes rapides :</b>\n"
            f"• /scan — Scanner les {total_wl} indices en direct\n"
            "• /top — Setups A+, B+ et Pullbacks pré-ciblés\n"
            "• /chart R_50 — Fiche &amp; lien direct TradingView\n"
            "• /stats — État du compte ($30 / 1R=$2.50 · max $6)\n"
            "• /open /close — Journaliser tes trades MT5\n"
            f"• /help — Guide École de Trading &amp; liste des {total_wl} codes"
        )
        markup = {"inline_keyboard": [[{"text": "🌐 Ouvrir Dashboard Live", "url": app_url}]]}
        return msg, markup

    if cmd == "/scan":
        payload = await run_once_async(watchlist, persist=False)
        msg = _format_radar_summary(payload)
        markup = {"inline_keyboard": [[{"text": "🌐 Voir Tableau Complet Live", "url": app_url}]]}
        return msg, markup

    if cmd == "/top":
        payload = await run_once_async(watchlist, persist=False)
        interesting = [r for r in payload["results"] if r["status"] != "NO-TRADE"][:6]
        if not interesting:
            return "😴 Aucun indice en tendance claire (tous <code>NO-TRADE</code> pour l'instant).", None
        lines = [f"🎯 <b>TOP OPPORTUNITÉS ({html.escape(payload['scan_utc'])})</b>", ""]
        buttons = []
        for r in interesting:
            note = html.escape(str(r.get("pre_stage_watch") or r.get("note") or ""))
            live_p = r.get("live_price") if r.get("live_price") is not None else "N/D"
            closed_p = r.get("closed_price") if r.get("closed_price") is not None else "N/D"
            tb = str(r.get("tick_badge") or get_mt5_asset_meta(r).get("tick_badge") or "")
            tb_txt = f" [{html.escape(tb)}]" if tb else ""
            lines.append(
                f"• <b>{r['status']}</b> <code>{html.escape(r['deriv_code'])}</code>{tb_txt} ({r['score']}) | Live <code>{live_p}</code> (Fermé <code>{closed_p}</code>) | ADX {r.get('adx')} | RSI1h {fmt_num(r.get('rsi_1h'), 0)} | R:R {fmt_num(r.get('rr_struct'), 1)}\n  ↳ <i>{note}</i>"
            )
            if len(buttons) < 3:
                buttons.append([{"text": f"📈 TradingView : {r['deriv_code']}{tb_txt}", "url": tv_chart_url(r["symbol"])}])
        return "\n".join(lines), {"inline_keyboard": buttons}

    if cmd == "/chart":
        if not args:
            return "ℹ️ Utilisation : <code>/chart R_50</code> (exemples : <code>JD75</code>, <code>R_75</code>, <code>1HZ150V</code>, <code>1HZ5V</code>).", None
        item = _resolve_watchlist_item(args[0], watchlist)
        if not item:
            return f"❌ Indice inconnu : <code>{html.escape(args[0])}</code>. Tape /help pour la liste des {total_wl} codes.", None
        raw = await fetch_all_market_data([item])
        bundle = prepare_chart_bundle(item, raw.get((item["symbol"], "5"), []), raw.get((item["symbol"], "60"), []))
        return _format_chart_card(bundle["analysis"])

    if cmd == "/stats":
        stats = await store.get_stats()
        return _format_stats_message(stats), None

    if cmd == "/open":
        if len(args) < 4:
            return (
                "ℹ️ <b>Enregistrer un trade MT5 :</b>\n"
                "<code>/open &lt;CODE&gt; &lt;LONG|SHORT&gt; &lt;ENTRY&gt; &lt;SL&gt; [TP1] [TP2] [LOT]</code>\n"
                "Exemple : <code>/open R_50 LONG 79.07 78.30 80.61 81.00 0.01</code>"
            ), None
        item = _resolve_watchlist_item(args[0], watchlist)
        symbol = item["symbol"] if item else args[0].upper()
        try:
            direction = args[1]
            entry = float(args[2])
            sl = float(args[3])
            tp1 = float(args[4]) if len(args) > 4 else None
            tp2 = float(args[5]) if len(args) > 5 else None
            lot = float(args[6]) if len(args) > 6 else None
            row, stats = await store.open_trade(symbol, direction, entry, sl, tp1=tp1, tp2=tp2, lot=lot)
            return (
                f"✅ <b>Trade enregistré : <code>{row['trade_id']}</code></b>\n"
                f"• {html.escape(row['symbol'])} <b>{row['direction']}</b> @ <code>{row['entry_price']}</code>\n"
                f"• SL <code>{row['sl_price']}</code> | TP1 <code>{row['tp1_price']}</code> | TP2 <code>{row['tp2_price']}</code> (R:R <code>{row['planned_rr']}</code>)\n"
                f"• Risque : <code>${row['risk_usd']}</code> | Balles restantes : <code>{stats['bullets_left']}</code>"
            ), None
        except Exception as exc:
            return f"❌ Erreur <code>/open</code> : {html.escape(str(exc))}", None

    if cmd == "/close":
        if len(args) < 2:
            return (
                "ℹ️ <b>Clôturer un trade MT5 :</b>\n"
                "<code>/close &lt;ID|LAST&gt; &lt;EXIT&gt; [GRADE] [YES|NO]</code>\n"
                "Exemple : <code>/close LAST 80.61 A+ YES</code>"
            ), None
        try:
            exit_p = float(args[1])
            grade = args[2] if len(args) > 2 else "N/D"
            rule_f = args[3] if len(args) > 3 else "YES"
            row, stats = await store.close_trade(args[0], exit_p, grade=grade, rule_followed=rule_f)
            return (
                f"🏁 <b>Trade clôturé : <code>{row['trade_id']}</code> ({row['status']})</b>\n"
                f"• Résultat : <code>{row['realized_r']}R</code> (<code>${row['pnl_usd']}</code>)\n"
                f"• Nouvelle Equity : <code>${stats['equity_usd']:.2f}</code> | Balles ${float(stats.get('risk_per_trade_usd') or TARGET_RISK_USD):.2f} : <code>{stats['bullets_left']}</code> | Garde-fou : <b>{stats['guardrail_status']}</b>"
            ), None
        except Exception as exc:
            return f"❌ Erreur <code>/close</code> : {html.escape(str(exc))}", None

    # Default /help
    code_items = []
    for i in watchlist:
        tb = get_mt5_asset_meta(i).get("tick_badge", "")
        tag = f" [{tb}]" if tb else ""
        code_items.append(f"<code>{html.escape(i['deriv_code'])}</code>{html.escape(tag)}")
    codes = ", ".join(code_items)
    help_msg = (
        "🎓 <b>Guide École de Trading &amp; Commandes (v3.0 Anti-FOMO)</b>\n\n"
        "• <b>Double Alignement 5m + 1h Hors-Kumo</b> : nuages 5m et 1h alignés + ADX 5m ≥ 25 + ADX 1h ≥ 20\n"
        "• <b>Anti-Élastique Ichimoku</b> : bloque tout BOS parti loin de Tenkan (&gt;1.05 ATR à l'ouverture ou &gt;1.95 ATR à la clôture)\n"
        "• <b>1re Bougie BOS ou Repli</b> : interdit d'acheter/vendre la 6e bougie d'un rallye (RSI 5m ≤ 68 en BUY)\n"
        "• <b>SL Structurel sous Tenkan</b> + <b>R:R ≥ 2.0</b> ($2.50 cible, plafond lot min $6.00 sur compte $30)\n"
        "• <b>Anti-Poursuite ≤ 0.40 ATR</b> : bloque tout ticket déjà parti loin de l'entrée (cooldown 30m)\n\n"
        f"📋 <b>{total_wl} Codes Deriv vérifiés :</b>\n{codes}"
    )
    return help_msg, {"inline_keyboard": [[{"text": "🌐 Ouvrir Dashboard Live", "url": app_url}]]}


@app.post("/api/telegram")
async def api_telegram(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> JSONResponse:
    expected_secret = _env("TELEGRAM_WEBHOOK_SECRET")
    if expected_secret:
        if not x_telegram_bot_api_secret_token or not secrets.compare_digest(
            x_telegram_bot_api_secret_token, expected_secret
        ):
            raise HTTPException(status_code=403, detail="Forbidden webhook secret")

    update = await request.json()
    message = update.get("message") or update.get("edited_message")
    if not message or not message.get("text"):
        return JSONResponse({"ok": True, "ignored": "no_text"})

    chat_id = str(message.get("chat", {}).get("id", ""))
    allowed_chat = _env("TELEGRAM_CHAT_ID")
    if allowed_chat and chat_id != allowed_chat:
        return JSONResponse({"ok": True, "ignored": "unauthorized_chat"})

    parts = message["text"].strip().split()
    cmd = parts[0].split("@")[0].lower() if parts else ""
    args = parts[1:]
    if cmd == "/chart" and args:
        item = _resolve_watchlist_item(args[0], load_verified_deriv_watchlist())
        if item:
            raw = await fetch_all_market_data([item])
            bundle = prepare_chart_bundle(item, raw.get((item["symbol"], "5"), []), raw.get((item["symbol"], "60"), []))
            caption, markup = _format_chart_card(bundle["analysis"])
            try:
                png_bytes = render_chart_png(bundle)
                ok = await send_telegram_photo(
                    chat_id,
                    png_bytes,
                    caption=caption,
                    filename=f"{item['deriv_code']}_5m.png",
                    reply_markup=markup,
                )
                if ok:
                    return JSONResponse({"ok": True, "photo": True})
            except Exception:
                pass
            await send_telegram_message(chat_id, caption, reply_markup=markup)
            return JSONResponse({"ok": True, "photo": False})

    reply_text, markup = await _handle_telegram_command(chat_id, message["text"], _base_app_url(request))
    await send_telegram_message(chat_id, reply_text, reply_markup=markup)
    return JSONResponse({"ok": True})


@app.get("/", response_class=HTMLResponse)
async def dashboard_page() -> HTMLResponse:
    html_doc = """<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Antigravity Deriv Sniper — Live Cloud</title>
  <style>
    :root { --bg:#070b12; --card:#101724; --border:#1f2a3c; --text:#e6edf7; --muted:#8fa3bf; --green:#00e676; --cyan:#00b0ff; --amber:#ffb300; --red:#ff5252; }
    * { box-sizing:border-box; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }
    body { margin:0; background:var(--bg); color:var(--text); padding:16px; }
    .wrap { max-width:1100px; margin:0 auto; }
    .top { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; margin-bottom:16px; }
    h1 { font-size:20px; margin:0; letter-spacing:.3px; }
    .sub { color:var(--muted); font-size:13px; margin-top:4px; }
    button { background:linear-gradient(135deg,#00c853,#00b0ff); color:#041019; border:0; border-radius:10px; padding:10px 16px; font-weight:700; cursor:pointer; }
    button:disabled { opacity:.6; cursor:wait; }
    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; margin-bottom:16px; }
    .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:12px 14px; }
    .k { color:var(--muted); font-size:12px; }
    .v { font-size:20px; font-weight:700; margin-top:4px; }
    .tbl-wrap { background:var(--card); border:1px solid var(--border); border-radius:12px; overflow-x:auto; }
    table { width:100%; border-collapse:collapse; font-size:13px; }
    th, td { padding:10px 12px; text-align:left; border-bottom:1px solid var(--border); }
    th { color:var(--muted); font-weight:600; font-size:12px; }
    .badge { display:inline-block; padding:3px 8px; border-radius:6px; font-weight:700; font-size:11px; }
    .ap { background:rgba(0,230,118,.18); color:var(--green); }
    .bp { background:rgba(0,176,255,.18); color:var(--cyan); }
    .pb { background:rgba(255,179,0,.18); color:var(--amber); }
    .wt { background:rgba(143,163,191,.15); color:var(--text); }
    .nt { background:rgba(143,163,191,.08); color:var(--muted); }
    a.tv { color:var(--cyan); text-decoration:none; font-weight:600; white-space:nowrap; }
    .note { color:var(--muted); font-size:12px; max-width:320px; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h1>🎯 Antigravity Deriv Sniper — Radar Cloud 24h/24</h1>
      <div class="sub" id="meta">Chargement du scan live TradingView WebSocket...</div>
    </div>
    <button id="refreshBtn" onclick="loadLive()">🔄 Scanner maintenant</button>
  </div>
  <div class="grid">
    <div class="card"><div class="k">Equity Prop-Firm</div><div class="v" id="equity">--</div></div>
    <div class="card"><div class="k">Balles 1R ($2.50)</div><div class="v" id="bullets">--</div></div>
    <div class="card"><div class="k">Garde-Fou</div><div class="v" id="guard">--</div></div>
    <div class="card"><div class="k">Signaux A+ / B+</div><div class="v" id="signals">--</div></div>
    <div class="card"><div class="k">Pullbacks Pré-Ciblés</div><div class="v" id="pullbacks">--</div></div>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead>
        <tr><th>Statut</th><th>Indice</th><th>Live / Fermé</th><th>Nuage</th><th>ADX</th><th>RSI 1h</th><th>R:R</th><th>SL / TP1</th><th>Note / Zone</th><th>Graphique</th></tr>
      </thead>
      <tbody id="rows"><tr><td colspan="10">Connexion WebSocket...</td></tr></tbody>
    </table>
  </div>
</div>
<script>
function badgeClass(st) {
  if (st.startsWith('A+')) return 'badge ap';
  if (st.startsWith('B+')) return 'badge bp';
  if (st === 'PULLBACK') return 'badge pb';
  if (st === 'WATCH') return 'badge wt';
  return 'badge nt';
}
async function loadLive() {
  const btn = document.getElementById('refreshBtn');
  btn.disabled = true;
  try {
    const res = await fetch('/api/live');
    const data = await res.json();
    const s = data.scan;
    const j = data.journal;
    document.getElementById('meta').textContent = `${s.scan_utc} • ${s.symbols_fetched}/${s.total_symbols || s.results.length} indices en ${s.elapsed_s}s (0 Mo RAM PC)`;
    document.getElementById('equity').textContent = `$${j.equity_usd.toFixed(2)} (${j.cum_r >= 0 ? '+' : ''}${j.cum_r.toFixed(2)}R)`;
    document.getElementById('bullets').textContent = `${j.bullets_left}`;
    document.getElementById('guard').textContent = j.guardrail_status;
    document.getElementById('signals').textContent = `${s.a_plus_count} A+ / ${s.b_plus_count} B+`;
    document.getElementById('pullbacks').textContent = `${s.pullback_count}`;
    const tb = document.getElementById('rows');
    tb.innerHTML = '';
    for (const r of s.results) {
      const tr = document.createElement('tr');
      const sltp = r.sl_est ? `${r.sl_est} → ${r.tp1_est}` : 'N/D';
      const note = r.pre_stage_watch || r.note || '';
      const tickPill = r.tick_badge ? `<span class="badge ${r.tick_badge === '2s' ? 'pb' : (r.tick_badge === '1s' ? 'bp' : 'nt')}" style="margin-left:6px">${r.tick_badge}</span>` : '';
      tr.innerHTML = `
        <td><span class="${badgeClass(r.status)}">${r.status} (${r.score})</span></td>
        <td><b>${r.name}</b>${tickPill}<br><small style="color:#8fa3bf">${r.deriv_code}</small></td>
        <td><b>${r.live_price ?? 'N/D'}</b><br><small style="color:#8fa3bf">Fermé: ${r.closed_price ?? 'N/D'}</small></td>
        <td>${r.kumo_state ?? 'N/D'}</td>
        <td>${r.adx != null ? r.adx.toFixed(1) : 'N/D'}</td>
        <td>${r.rsi_1h != null ? Math.round(r.rsi_1h) : 'N/D'}</td>
        <td>${r.rr_struct != null ? r.rr_struct.toFixed(1) : 'N/D'}</td>
        <td><small>${sltp}</small></td>
        <td class="note">${note}</td>
        <td><a class="tv" href="/api/chart.png?symbol=${encodeURIComponent(r.deriv_code)}" target="_blank" rel="noopener">🖼️ PNG</a> · <a class="tv" href="${r.tv_url}" target="_blank" rel="noopener">📈 TV</a></td>`;
      tb.appendChild(tr);
    }
  } catch (err) {
    document.getElementById('meta').textContent = 'Erreur de chargement : ' + err;
  } finally {
    btn.disabled = false;
  }
}
loadLive();
</script>
</body>
</html>"""
    return HTMLResponse(html_doc)
