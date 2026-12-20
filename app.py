import os, re, uuid, sqlite3, secrets, time, json, base64, threading, urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from flask import Flask, request, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
def _pick_db_path():
    # Use DB_PATH if set. Otherwise use the app folder, falling back to /tmp when the folder is read-only (e.g. on Heroku).
    env = os.environ.get('DB_PATH')
    if env:
        return env
    local = os.path.join(BASE, 'dashboard.db')
    try:
        with open(local, 'a'):
            pass
        return local
    except OSError:
        return os.path.join('/tmp', 'dashboard.db')

DB_PATH = _pick_db_path()
SESSION_SECONDS = 2 * 60 * 60
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024

UNITS = ['Hour', 'Day', 'Month', 'Year', 'Lifetime']
USD_LKR_RATE = 350                      # fixed display rate: $1 = Rs 350
SL_TZ = timezone(timedelta(hours=5, minutes=30))   # Sri Lanka time (no DST)
LAST_SEEN = {}                          # name -> unix time of last activity (for "online now")
AWAY_SECONDS = 15 * 60                  # coming back after this long counts as "online again"
ONLINE_SECONDS = 3 * 60                 # seen within this long = online now
DEFAULT_ADMIN_USER = 'ShadowXcheatZz'
DEFAULT_ADMIN_PASS_HASH = 'scrypt:32768:8:1$ytqB0bcD1xPR0h7B$e3a7b965a93336ad98c1cd807ee87e7d4849b26a3b9ed9c71edabf4c36bd746b820030bed5216cb371ffd6e05ef39d18f105016ccd2f05c8c104683d31b7ac14'

INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ShadowXcheatZz | Reseller Portal</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@400;500;600;700&display=swap" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@700;800&display=swap" rel="stylesheet">
<style>
:root{--bg:#0a0614;--panel:#120b22;--line:#2a1c4a;--txt:#ece8ff;--mut:#8f84b4;--acc:#8b5cf6;--acc2:#a78bfa;--red:#ff3b5c;--ok:#22c55e;--ease:cubic-bezier(.2,.8,.2,1)}
*{box-sizing:border-box}
html,body{overflow-x:hidden;width:100%;max-width:100%;margin:0;background:radial-gradient(ellipse at 50% -10%,#24124a 0%,var(--bg) 55%) fixed;color:var(--txt);font-family:Roboto,"Segoe UI",system-ui,-apple-system,sans-serif;font-size:14px;line-height:1.45;min-height:100%}
.hidden{display:none!important}
h1{font-size:18px;margin:0;font-weight:700}
h2{font-size:15px;margin:0 0 12px;font-weight:600}
.eyebrow{font-size:10px;letter-spacing:2px;color:var(--mut);text-transform:uppercase}
.muted{color:var(--mut);font-size:12px}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all}
.empty{text-align:center;color:var(--mut);padding:14px}

/* login */
.login-screen{position:fixed;inset:0;display:grid;place-items:center;padding:18px;z-index:20;transition:opacity .35s var(--ease)}
.login-screen.leaving{opacity:0}
.login-card{width:100%;max-width:340px;background:linear-gradient(180deg,#170e2e,#0e0820);border:1px solid var(--line);border-radius:18px;padding:26px 22px;box-shadow:0 0 40px rgba(139,92,246,.18);animation:cardFade .4s ease}
.login-card .field{margin-top:12px}
.login-hint{text-align:center;margin-top:16px;font-size:12px;color:#fff;font-weight:600}
.login-loading{display:none;align-items:center;justify-content:center;gap:9px;margin:14px auto 0;color:#c9a8ff;font-size:12px;letter-spacing:1px}.login-loading.show{display:flex}.login-spinner{width:16px;height:16px;border:2px solid rgba(190,145,255,.25);border-top-color:#c47bff;border-right-color:#ffad55;border-radius:50%;animation:loginSpin .7s linear infinite;flex:0 0 auto}
.hg-row{display:flex;align-items:center;gap:12px;margin:16px 0;padding:14px;border:1px solid rgba(139,92,246,.35);border-radius:12px;cursor:pointer;color:#efe9ff;font-weight:600}
.hg-row input{width:22px;height:22px;margin:0;accent-color:var(--acc);flex:0 0 auto}
.hg-loading{display:flex;align-items:center;justify-content:center;gap:10px;color:#c9a8ff;padding:24px 0;font-size:14px;letter-spacing:1px}
.welcome-splash{position:fixed;inset:0;z-index:60;display:flex;align-items:center;justify-content:center;width:100%;max-width:100vw;min-height:100vh;min-height:100dvh;height:100%;padding:24px max(18px,env(safe-area-inset-right)) 24px max(18px,env(safe-area-inset-left));overflow:hidden;box-sizing:border-box;background:radial-gradient(circle at 50% 40%,#1b1033,#07050d 70%);transition:opacity .45s ease}
.welcome-splash.out{opacity:0;pointer-events:none}
.ws-inner{text-align:center;width:100%;max-width:420px;min-width:0;margin:0 auto;box-sizing:border-box}
.ws-logo{font-weight:800;letter-spacing:clamp(1.5px,1vw,3px);color:#c9a8ff;font-size:clamp(11px,3.5vw,14px);overflow-wrap:anywhere}
.ws-name{margin:12px 0 18px;font-size:clamp(18px,5.5vw,22px);font-weight:700;color:#fff;max-width:100%;overflow-wrap:anywhere;word-break:break-word;line-height:1.25}
@media(max-width:480px){.login-screen{padding:16px;min-height:100vh;min-height:100dvh}.login-card{max-width:100%;padding:22px 18px}.welcome-splash{min-height:100dvh}}
.ws-bar{width:180px;height:4px;border-radius:4px;background:rgba(255,255,255,.12);overflow:hidden;margin:0 auto}
.ws-bar span{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--acc),#ffad55);animation:wsBar 1.2s ease forwards}
@keyframes wsIn{from{opacity:0;transform:translateY(10px) scale(.97)}to{opacity:1;transform:none}}
@keyframes wsBar{to{width:100%}}
@keyframes cardFade{from{opacity:0}to{opacity:1}}
.login-card .btn:hover,.login-card .btn:active,.login-card button:hover,.login-card button:active{transform:none!important}
.vps-tabs{display:flex;gap:8px;margin:12px 0;flex-wrap:wrap}
.vps-tab{flex:1;min-width:110px;padding:10px;border-radius:12px;border:1px solid var(--line);background:transparent;color:#efe9ff;font-weight:700;cursor:pointer}
.vps-tab.active{background:linear-gradient(90deg,#7c3aed,#a855f7);border-color:transparent}
.vps-grid{display:grid;grid-template-columns:1fr;gap:12px}
@media(min-width:720px){.vps-grid{grid-template-columns:1fr 1fr}}
.vps-card{border:1px solid var(--line);border-radius:16px;padding:16px;background:linear-gradient(180deg,#140c26,#0c0716)}
.vps-top{display:flex;justify-content:space-between;align-items:center}
.vps-price{font-size:28px;font-weight:800;margin:8px 0}
.vps-price small{font-size:13px;color:#a79bc4;font-weight:500}
.vps-specs{list-style:none;padding:0;margin:0 0 14px;color:#cfc6e6;font-size:14px;line-height:1.9}
.vps-pill{display:inline-block;padding:6px 12px;border-radius:999px;font-size:12px;font-weight:700}
.vps-pill.pend{background:rgba(250,204,21,.15);color:#fde047}
.vps-pill.off{background:rgba(148,163,184,.15);color:#cbd5e1}
.vps-pill.rej{background:rgba(239,68,68,.15);color:#fca5a5}
.ffg-status{display:inline-flex;align-items:center;gap:7px;font-weight:700}.ffg-dot{width:9px;height:9px;border-radius:50%;display:inline-block;background:#ef4444;box-shadow:0 0 9px currentColor}.ffg-dot.online{background:#22c55e;color:#22c55e}.ffg-dot.offline{background:#ef4444;color:#ef4444}.ffg-log{padding:10px 0;border-bottom:1px solid var(--line)}
.vps-active{width:100%;padding:12px;border-radius:12px;border:0;background:linear-gradient(90deg,#16a34a,#22c55e);color:#fff;font-weight:800;letter-spacing:.3px;cursor:default}
.vps-cred{font-size:14px;margin:6px 0;color:#e9e3ff}
.vps-total{font-size:16px;margin:12px 0}
.vps-row{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 0;border-bottom:1px solid var(--line);font-size:14px}
.vps-head{margin:6px 0 14px}
.vps-kicker{display:inline-block;padding:6px 12px;border-radius:999px;background:rgba(59,130,246,.15);color:#60a5fa;font-size:12px;font-weight:700}
.vps-wallet{margin-top:10px;display:inline-block;padding:8px 14px;border-radius:12px;border:1px solid rgba(34,197,94,.4);color:#4ade80;font-weight:700}
.vps-step{display:flex;gap:12px;align-items:flex-start;margin-bottom:12px}
.vps-num{width:30px;height:30px;border-radius:10px;display:grid;place-items:center;background:rgba(59,130,246,.2);color:#60a5fa;font-weight:800;flex:0 0 auto}
.vps-slots{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.vps-slot{display:flex;flex-direction:column;align-items:center;padding:14px 8px;border-radius:14px;border:1px solid var(--line);background:#0d1220;color:#cbd5e1;cursor:pointer}
.vps-slot b{font-size:22px;color:#fff}
.vps-slot span{font-size:12px}
.vps-slot.on{border-color:#3b82f6;background:rgba(59,130,246,.15);color:#93c5fd}
.vps-ramopt{display:block;width:100%;text-align:left;padding:14px;border-radius:14px;border:1px solid var(--line);background:#0d1220;color:#e5e7eb;cursor:pointer;margin-bottom:10px}
.vps-ramopt.on{border-color:#3b82f6;background:rgba(59,130,246,.12)}
.vps-ramopt b{display:block;margin:6px 0}
.vps-tag{font-size:11px;font-weight:800;padding:3px 8px;border-radius:6px;background:rgba(34,197,94,.15);color:#4ade80}
.vps-ramopt .vps-price{font-size:18px;font-weight:700;margin:0}
.vps-ramopt .vps-price small{font-size:12px;color:#94a3b8}
.vps-summary h3{margin:0 0 10px}
.vps-total-big{display:flex;justify-content:space-between;align-items:center;margin:14px 0 8px;font-size:18px}
.vps-total-big b{font-family:monospace;color:#60a5fa;font-size:22px}
.vps-fine{font-size:12px;text-align:center;margin-top:10px}
.vps-addrow{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
@keyframes loginSpin{to{transform:rotate(360deg)}}.login-card button:disabled{opacity:.78;cursor:wait;transform:none}
@keyframes cardIn{from{opacity:0;transform:none}to{opacity:1;transform:none}}

/* app shell */
.app{min-height:100vh}
.app.entering{animation:appIn .55s var(--ease)}
@keyframes appIn{from{opacity:0;transform:none}to{opacity:1;transform:none}}
.wrap{max-width:1000px;margin:0 auto;padding:12px 14px 40px}
header{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:10px 0 14px;border-bottom:1px solid var(--line);margin-bottom:12px}
.brand{font-size:16px;font-weight:700}
.brand span{color:var(--acc)}
.headright{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.settings-trigger{width:42px;height:42px;display:grid;place-items:center;border:1px solid var(--line);border-radius:12px;background:linear-gradient(145deg,#1b1032,#0c0719);color:#c4a7ff;font-size:23px;cursor:pointer;box-shadow:0 5px 16px rgba(0,0,0,.25);transition:transform .18s var(--ease),border-color .2s,background .2s}
.settings-trigger:hover{transform:translateY(-1px);border-color:var(--acc);background:linear-gradient(145deg,#29164a,#120b22)}
.settings-trigger:active{transform:scale(.95)}
.pill{font-size:12px;border:1px solid var(--line);background:#0c0719;border-radius:999px;padding:6px 12px;color:var(--mut)}
.pill b{color:var(--txt)}
footer{text-align:center;color:#5b5080;font-size:11px;letter-spacing:1.5px;margin-top:24px}

/* nav */
#nav{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px}
#nav button{font:inherit;font-size:12px;font-weight:600;letter-spacing:.5px;padding:8px 13px;border-radius:10px;border:1px solid var(--line);background:#0c0719;color:var(--mut);cursor:pointer}
#nav button.active{background:linear-gradient(135deg,var(--acc),var(--acc2));border-color:transparent;color:#fff;box-shadow:0 6px 18px rgba(139,92,246,.35)}
#nav button:hover:not(.active){color:var(--txt);border-color:#3d2a66}

.settings-backdrop{display:none;position:fixed;inset:0;background:rgba(0,0,0,.62);z-index:70;backdrop-filter:blur(3px)}
.settings-backdrop.open{display:block}
.settings-menu{display:block;position:fixed;z-index:71;left:0;top:0;bottom:0;width:min(310px,86vw);overflow-y:auto;padding:18px 14px 28px;background:linear-gradient(180deg,#170e2e,#090611);border-right:1px solid var(--line);box-shadow:18px 0 50px rgba(0,0,0,.55);transform:translateX(-105%);transition:transform .28s var(--ease);visibility:hidden}
.settings-menu.open{transform:translateX(0);visibility:visible}
.settings-menu button{display:block;width:100%;font:inherit;font-size:13px;font-weight:600;padding:11px 12px;margin:6px 0;border:1px solid var(--line);border-radius:10px;color:var(--mut);background:#120b22;cursor:pointer;text-align:left}
.settings-menu button.active{background:linear-gradient(135deg,var(--acc),var(--acc2));color:#fff;border-color:transparent}
.drawer-title{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:5px 2px 14px;margin-bottom:10px;border-bottom:1px solid var(--line)}
.drawer-title b{font-size:15px}.drawer-section{font-size:10px;letter-spacing:1.6px;color:var(--mut);text-transform:uppercase;margin:16px 4px 6px}
.drawer-actions{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-top:8px}.drawer-actions .btn{width:100%}
.proof-image{display:block;max-width:100%;max-height:65vh;margin:10px auto;border-radius:12px}
.ticket{border:1px solid var(--line);background:#0c0719;border-radius:12px;padding:12px;margin:10px 0}
.ticket-message{padding:8px 10px;margin:7px 0;border-left:2px solid var(--acc);background:#120b22;border-radius:7px}
.ticket-message small{color:var(--mut)}
.download-item{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid #1d1338}
/* pages + panels */
.page{display:none}
.page.active{display:block;animation:pageIn .45s var(--ease)}
@keyframes pageIn{from{opacity:0;transform:none}to{opacity:1;transform:none}}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.panel{background:linear-gradient(180deg,#140c26,#0d0719);border:1px solid var(--line);border-radius:16px;padding:16px;margin-bottom:12px;transition:transform .3s var(--ease),box-shadow .3s var(--ease),border-color .3s}
.panel:hover{border-color:#3d2a66;box-shadow:0 12px 28px rgba(0,0,0,.4)}
.grid .panel{margin-bottom:0}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:12px}
.stat{background:#0d0719;border:1px solid var(--line);border-radius:14px;padding:12px}
.stat small{display:block;color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:1px}
.stat strong{display:block;font-size:20px;margin-top:4px;color:#fff}
.notice{background:#0c0719;border:1px dashed #3d2a66;border-radius:12px;padding:10px 12px;font-size:12px;color:var(--mut);margin:10px 0}

/* forms */
.field{margin-bottom:10px}
.field label{display:block;font-size:12px;color:var(--mut);margin-bottom:5px}
input,select,textarea{width:100%;font:inherit;font-size:14px;color:var(--txt);background:#05030b;border:1px solid var(--line);border-radius:10px;padding:10px 12px;outline:none;transition:border-color .25s,box-shadow .25s}
input:focus,select:focus,textarea:focus{border-color:var(--acc);box-shadow:0 0 0 3px rgba(139,92,246,.2)}
textarea{min-height:90px;font-family:ui-monospace,Consolas,monospace;font-size:13px}

/* buttons */
.btn{position:relative;overflow:hidden;font:inherit;font-size:13px;font-weight:600;padding:9px 14px;border-radius:10px;border:1px solid var(--line);background:#0c0719;color:var(--txt);cursor:pointer;transition:transform .18s var(--ease),box-shadow .25s var(--ease),filter .25s}
.btn:hover{transform:translateY(-1px);filter:brightness(1.1)}
.btn:active{transform:scale(.97)}
.btn.primary{background:linear-gradient(135deg,var(--acc),var(--acc2));border-color:transparent;color:#fff;box-shadow:0 8px 20px rgba(139,92,246,.3)}
.btn.primary:hover{box-shadow:0 10px 26px rgba(139,92,246,.45)}
.btn.wide{display:block;width:100%;margin-top:8px}
.btn.danger{border-color:#5a1a2a;color:#ff8ea0;background:#1a0a12}
.btn.danger:hover{background:var(--red);color:#fff;border-color:transparent}
.btn.gold{border-color:#4a3a10;color:#fbd46a}
.ripple{position:absolute;border-radius:50%;background:rgba(255,255,255,.35);transform:scale(0);animation:rip .6s ease-out forwards;pointer-events:none}
@keyframes rip{to{transform:scale(2.6);opacity:0}}

/* tables */
.tablewrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-size:11px;font-weight:600;color:var(--mut);text-transform:uppercase;letter-spacing:.8px;padding:8px 6px;border-bottom:1px solid var(--line)}
td{padding:9px 6px;border-bottom:1px solid #1d1338;vertical-align:middle;word-break:break-word}
tbody tr{animation:rowIn .4s var(--ease) both}
@keyframes rowIn{from{opacity:0;transform:translateX(-6px)}to{opacity:1;transform:none}}

/* my keys dropdown */
.mykeys-menu{display:none;background:#0c0719;border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:12px;box-shadow:0 14px 32px rgba(0,0,0,.4)}
.mykeys-menu.open{display:block;animation:pageIn .3s var(--ease)}
.mykeys-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.mykeys-actions{display:flex;gap:6px;flex-wrap:wrap}
.mykeys-row{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:9px 0;border-bottom:1px solid #1d1338}
.mykeys-value{font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all}
.mykeys-empty{color:var(--mut);font-size:12px;padding:6px 0}

/* toast */
.toast{position:fixed;left:50%;bottom:18px;transform:translate(-50%,24px);opacity:0;background:#140c26;border:1px solid var(--acc);color:var(--txt);padding:10px 16px;border-radius:12px;font-size:13px;box-shadow:0 10px 30px rgba(0,0,0,.5);transition:opacity .35s var(--ease),transform .4s var(--ease);pointer-events:none;z-index:50;max-width:90vw}
.toast.show{opacity:1;transform:translate(-50%,0)}
@media(max-width:700px){.grid{grid-template-columns:1fr}.stats{grid-template-columns:1fr}}
@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
.pricebox{display:flex;gap:10px;margin:12px 0}
.pricebox>div{flex:1;background:#0c0719;border:1px solid var(--line);border-radius:14px;padding:12px}
.pricebox small{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:1px}
.pricebox strong{display:block;font-size:22px;margin-top:4px;color:#fff}
.keyrow{display:flex;justify-content:space-between;align-items:center;gap:10px;background:#0c0719;border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:8px 0}
.keyrow .pn{font-size:12px;color:#b79cff;font-weight:600;margin-bottom:3px}
.keyrow .mono{font-size:14px;color:#fff}
.link{color:#b79cff;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.link:hover{color:#fff}
.pos{color:#4ade80;font-weight:600}
.neg{color:#ff8ea0;font-weight:600}
.genbtn{margin-top:4px}
#genMsg{margin-top:12px}

input:disabled{opacity:.5;cursor:not-allowed}
.combo{position:relative}
.combobox{cursor:pointer}
.combo-list{display:none;position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:30;max-height:240px;overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;touch-action:pan-y;background:#0c0719;border:1px solid var(--acc);border-radius:12px;box-shadow:0 14px 32px rgba(0,0,0,.55)}
.combo-list.open{display:block}
.combo-item{padding:11px 12px;cursor:pointer;border-bottom:1px solid #1d1338}
.combo-item:last-child{border-bottom:0}
.combo-item:hover{background:#1d1338}
.combo-empty{padding:11px 12px;color:var(--mut)}
.totalsmall{border:1px solid var(--line);background:#0c0719;border-radius:10px;padding:10px 14px;color:var(--mut);font-size:13px;white-space:nowrap}
.totalsmall b{color:#fff;font-size:16px;margin-left:6px}
.genbtn{margin-top:12px}
.switch{display:inline-flex;align-items:center;gap:8px;font:inherit;font-size:12px;font-weight:600;padding:6px 8px 6px 12px;border-radius:999px;border:1px solid var(--line);background:#0c0719;color:var(--mut);cursor:pointer}
.switch b{color:var(--txt)}
.switch i{width:34px;height:20px;border-radius:999px;background:#2a1c4a;position:relative;transition:background .25s}
.switch i::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .25s var(--ease)}
.switch.on{border-color:var(--red)}
.switch.on i{background:var(--red)}
.switch.on i::after{transform:translateX(14px)}
.maint{position:fixed;inset:0;z-index:40;display:none;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;background:radial-gradient(ellipse at 50% 0,#24124a 0,#0a0614 60%)}
.maint.show{display:flex}
.maint .big{font-size:64px;margin-bottom:10px}
.maint h1{font-size:26px;margin-bottom:8px}
.maint p{max-width:340px;color:var(--mut);margin:0 0 20px}

/* ===== PREMIUM THEME (matches reference screenshot) ===== */
:root{--bg:#07040f;--acc:var(--acc);--acc2:var(--acc2);--line:rgba(139,92,246,.28);--mut:#8f84b4;--txt:#f1ecff}
html,body{font-family:Rajdhani,Roboto,"Segoe UI",system-ui,-apple-system,sans-serif;font-size:15px;font-weight:500;
background:
 radial-gradient(ellipse 85% 38% at 50% 105%,rgba(124,58,237,.34),transparent 70%),
 radial-gradient(ellipse 75% 30% at 50% -5%,rgba(139,92,246,.20),transparent 70%),
 linear-gradient(rgba(139,92,246,.055) 1px,transparent 1px) 0 0/34px 34px,
 linear-gradient(90deg,rgba(139,92,246,.055) 1px,transparent 1px) 0 0/34px 34px,
 #07040f;background-attachment:fixed;-webkit-font-smoothing:antialiased}
h1,h2,.btn,button,th{font-family:inherit}
h2{font-size:16px;font-weight:700;letter-spacing:.3px;margin:0 0 14px;color:#fff}
.wrap{max-width:1000px;padding:0 14px 40px}

/* top bar */
header.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:nowrap;
margin:0 -14px 16px;padding:12px 14px;background:rgba(8,4,17,.86);-webkit-backdrop-filter:blur(16px);backdrop-filter:blur(16px);
border-bottom:1px solid rgba(139,92,246,.22)}
.brandbox{display:flex;align-items:center;gap:12px;min-width:0}
.logo-tile{flex:0 0 auto;width:48px;height:48px;border-radius:15px;display:grid;place-items:center;color:#fff;
background:linear-gradient(145deg,#b45cff 0%,#7c3aed 55%,#5b21b6 100%);box-shadow:0 8px 22px rgba(139,92,246,.45),inset 0 1px 0 rgba(255,255,255,.3)}
.brandtxt{min-width:0;line-height:1.15}
.brand-title{font-size:18px;font-weight:700;color:#fff;letter-spacing:.2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.brand-sub{font-size:11px;font-weight:600;letter-spacing:3px;color:#9a8fc2;text-transform:uppercase;margin-top:3px;white-space:nowrap}
.balance-pill{flex:0 0 auto;padding:7px 15px;border-radius:999px;font-size:14px;font-weight:700;color:#fff;
background:linear-gradient(145deg,rgba(91,33,182,.55),rgba(46,16,101,.75));border:1px solid rgba(167,139,250,.55);box-shadow:0 0 18px rgba(139,92,246,.25)}
.balance-pill b{color:#fff}
.settings-trigger{flex:0 0 auto;width:48px;height:48px;border-radius:15px;border:1px solid rgba(167,139,250,.5);
background:linear-gradient(145deg,rgba(40,22,76,.9),rgba(16,9,32,.95));color:#eee4ff;box-shadow:0 6px 18px rgba(0,0,0,.35)}
.settings-trigger:hover{border-color:#a78bfa;background:linear-gradient(145deg,rgba(58,30,108,.95),rgba(22,12,44,.95))}

/* panels like the reference */
.panel{position:relative;border-radius:18px;padding:18px 16px 18px;
background:radial-gradient(110% 80% at 0% 0%,rgba(139,92,246,.20),transparent 48%),linear-gradient(180deg,#0d0818,#06030c);
border:1px solid rgba(139,92,246,.40);box-shadow:inset 0 1px 0 rgba(255,255,255,.04),0 18px 40px rgba(0,0,0,.45)}
.panel:hover{border-color:rgba(167,139,250,.6);box-shadow:inset 0 1px 0 rgba(255,255,255,.05),0 18px 44px rgba(0,0,0,.5)}
.stat,.pricebox>div,.keyrow,.ticket,.notice{background:rgba(0,0,0,.45);border-color:rgba(139,92,246,.25)}
.field{margin-bottom:14px}
.field label{font-size:14px;font-weight:500;color:#9b90c0;margin-bottom:7px}

/* inputs */
input,select,textarea{font-size:15px;font-weight:500;background-color:#000;border:1px solid rgba(139,92,246,.16);border-radius:14px;padding:13px 16px;color:#f1ecff}
input::placeholder,textarea::placeholder{color:#8f84b4;opacity:1}
input:focus,select:focus,textarea:focus{border-color:var(--acc);box-shadow:0 0 0 3px rgba(139,92,246,.22)}
select{-webkit-appearance:none;appearance:none;padding-right:42px;
background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23d9ccff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E");
background-repeat:no-repeat;background-position:right 15px center;background-size:16px}
input[type=file]{padding:10px 12px}
.combo input{padding-right:42px}
.combo::after{content:"";position:absolute;right:15px;top:0;bottom:0;width:16px;pointer-events:none;
background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23d9ccff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E") center/16px no-repeat}
.combo-list{background:#07040f;border:1px solid rgba(139,92,246,.6);border-radius:14px}
.combo-item{padding:13px 16px;border-bottom:1px solid rgba(139,92,246,.12)}
.combo-item:hover{background:rgba(139,92,246,.16)}

/* buttons */
.btn{font-size:14px;font-weight:700;letter-spacing:.3px;border-radius:14px;padding:11px 16px;background:rgba(20,12,38,.9);border:1px solid rgba(139,92,246,.3)}
.btn.primary{background:linear-gradient(100deg,#5b2bb3 0%,#7c3aed 55%,#9a6bf0 100%);border:0;color:#fff;box-shadow:0 10px 26px rgba(124,58,237,.38),inset 0 1px 0 rgba(255,255,255,.22)}
.btn.primary:hover{box-shadow:0 12px 32px rgba(139,92,246,.55),inset 0 1px 0 rgba(255,255,255,.25)}
.btn:disabled,.btn.primary:disabled{opacity:.55;cursor:not-allowed;transform:none;filter:none;box-shadow:none}
.btn.wide{padding:15px 16px;font-size:16px;margin-top:10px}
.genbtn{margin-top:18px}
.btn.danger{background:rgba(255,59,92,.08);border-color:rgba(255,59,92,.35)}

/* key generator page */
#generator{max-width:640px;margin-left:auto;margin-right:auto}
.qty-row{display:flex;gap:12px;align-items:center}
.qty-row input{width:92px;text-align:left}
.qty-row .totalsmall{flex:1;text-align:right;background:rgba(0,0,0,.45);border-color:rgba(139,92,246,.25);border-radius:14px;padding:12px 16px}

/* tables */
th{color:#9b90c0;border-bottom:1px solid rgba(139,92,246,.25)}
td{border-bottom:1px solid rgba(139,92,246,.1)}

/* ===== slide-in menu ===== */
.settings-backdrop{background:rgba(3,1,8,.7);-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px)}
.settings-menu{left:auto;right:0;width:min(340px,90vw);padding:18px 14px 28px;
background:radial-gradient(120% 50% at 100% 0%,rgba(139,92,246,.26),transparent 60%),linear-gradient(180deg,#130a24,#06030d);
border-left:1px solid rgba(139,92,246,.4);border-right:0;box-shadow:-20px 0 60px rgba(0,0,0,.65);transform:translateX(105%)}
.settings-menu.open{transform:none}
.drawer-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px}
.drawer-user{display:flex;align-items:center;gap:12px;min-width:0}
.avatar{flex:0 0 auto;width:46px;height:46px;border-radius:15px;display:grid;place-items:center;font-size:20px;font-weight:700;color:#fff;
background:linear-gradient(145deg,#b45cff,var(--acc2));box-shadow:0 6px 18px rgba(139,92,246,.4)}
.drawer-user b{display:block;font-size:16px;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:170px}
.role-badge{display:inline-block;margin-top:3px;font-size:10px;font-weight:700;letter-spacing:2px;padding:2px 9px;border-radius:999px;
color:#e6d9ff;background:rgba(139,92,246,.22);border:1px solid rgba(167,139,250,.45)}
.drawer-close{flex:0 0 auto;width:40px;height:40px;border-radius:12px;border:1px solid rgba(167,139,250,.35);background:rgba(20,12,38,.8);color:#e6d9ff;display:grid;place-items:center;cursor:pointer;padding:0}
.drawer-balance{display:flex;align-items:center;justify-content:space-between;padding:13px 16px;border-radius:16px;margin-bottom:6px;
background:linear-gradient(120deg,rgba(91,33,182,.5),rgba(30,12,66,.7));border:1px solid rgba(167,139,250,.4);color:#cfc2f2;font-size:14px}
.drawer-balance b{color:#fff;font-size:19px}
.settings-menu .drawer-section{font-size:11px;font-weight:700;letter-spacing:2.4px;color:#7d70a8;margin:18px 6px 6px}
.settings-menu .mi{display:flex;align-items:center;gap:13px;width:100%;margin:3px 0;padding:12px 13px;border:1px solid transparent;border-radius:14px;
background:transparent;color:#d8cef4;font:inherit;font-size:15px;font-weight:600;text-align:left;cursor:pointer;transition:background .2s,border-color .2s,transform .15s}
.settings-menu .mi svg{flex:0 0 auto;color:#a78bfa}
.settings-menu .mi span{flex:1}
.settings-menu .mi:hover{background:rgba(139,92,246,.13);border-color:rgba(139,92,246,.3)}
.settings-menu .mi:active{transform:scale(.98)}
.settings-menu .mi.active{background:linear-gradient(100deg,#5b2bb3,var(--acc));border-color:transparent;color:#fff;box-shadow:0 8px 22px rgba(124,58,237,.4)}
.settings-menu .mi.active svg{color:#fff}
.settings-menu .mi .state{font-style:normal;font-size:12px;color:#9b90c0;margin-right:2px}
.settings-menu .mi .tog{flex:0 0 auto;width:38px;height:22px;border-radius:999px;background:#2a1c4a;position:relative;transition:background .25s}
.settings-menu .mi .tog::after{content:"";position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .25s var(--ease)}
.settings-menu .mi.on .tog{background:var(--red)}
.settings-menu .mi.on .tog::after{transform:translateX(16px)}
.settings-menu .mi.on .state b{color:#ff8ea0}
.settings-menu .mi.logout{margin-top:18px;color:#ff9db0;background:rgba(255,59,92,.07);border-color:rgba(255,59,92,.3)}
.settings-menu .mi.logout svg{color:#ff8ea0}
.settings-menu .mi.logout:hover{background:rgba(255,59,92,.16)}
footer{color:#5b5080}

/* fixes */
.settings-menu .drawer-close{display:grid;place-items:center;width:40px;height:40px;margin:0;padding:0;flex:0 0 auto;text-align:center}
.brand-sub{letter-spacing:2.4px}
@media(max-width:400px){.brand-sub{font-size:10px;letter-spacing:1.8px}.brand-title{font-size:17px}.logo-tile{width:44px;height:44px}.settings-trigger{width:44px;height:44px}.brandbox{gap:10px}.balance-pill{padding:6px 12px}}

/* ===== v3: currency, wallet, analytics, discord ===== */
.cur-wrap{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 2px 2px;color:#9b90c0;font-size:14px}
.settings-menu .cur-seg{display:inline-flex;padding:3px;border-radius:12px;background:rgba(0,0,0,.5);border:1px solid rgba(139,92,246,.3)}
.settings-menu .cur-seg button{display:block;width:auto;margin:0;padding:7px 14px;border:0;border-radius:9px;background:transparent;color:#a99dd0;font:inherit;font-size:13px;font-weight:700;letter-spacing:.4px;cursor:pointer}
.settings-menu .cur-seg button.on{background:linear-gradient(100deg,#5b2bb3,var(--acc));color:#fff;box-shadow:0 4px 14px rgba(124,58,237,.45)}
.balance-pill{cursor:pointer}
.center{text-align:center}
.hint{font-size:12px;color:#8f84b4;margin-top:6px}

/* wallet */
.wallet-hero{position:relative;overflow:hidden;border-radius:22px;padding:20px 18px 16px;margin-bottom:14px;color:#fff;
background:radial-gradient(120% 120% at 100% 0%,rgba(196,132,252,.55),transparent 55%),linear-gradient(135deg,#4c1d95 0%,var(--acc2) 55%,#2e1065 100%);
border:1px solid rgba(196,167,255,.45);box-shadow:0 18px 44px rgba(91,33,182,.45),inset 0 1px 0 rgba(255,255,255,.2)}
.wallet-hero::after{content:"";position:absolute;right:-40px;bottom:-60px;width:180px;height:180px;border-radius:50%;border:28px solid rgba(255,255,255,.06);pointer-events:none}
.wh-row{display:flex;justify-content:space-between;align-items:center}
.wh-label{font-size:13px;letter-spacing:2px;text-transform:uppercase;color:#e4d7ff;font-weight:600}
.wh-badge{font-size:11px;font-weight:700;letter-spacing:1.5px;padding:3px 10px;border-radius:999px;background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.3)}
.wh-amt{font-size:38px;font-weight:700;letter-spacing:.5px;margin:8px 0 14px;line-height:1.1;word-break:break-word}
.wh-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;position:relative;z-index:1}
.wh-stats>div{background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:9px 10px}
.wh-stats small{display:block;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#d9c9ff}
.wh-stats b{display:block;font-size:15px;margin-top:2px;word-break:break-word}
.pay-info{border-radius:16px;padding:12px 14px;margin-bottom:16px;background:rgba(139,92,246,.09);border:1px dashed rgba(167,139,250,.5)}
.pi-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;letter-spacing:2px;text-transform:uppercase;color:#b9a6ee;font-weight:700}
.pi-body{white-space:pre-line;color:#efe9ff;font-size:15px;line-height:1.5;word-break:break-word}
.mini{font:inherit;font-size:12px;font-weight:700;padding:5px 12px;border-radius:999px;border:1px solid rgba(167,139,250,.5);background:rgba(139,92,246,.18);color:#e9ddff;cursor:pointer;letter-spacing:.5px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.chip{font:inherit;font-size:14px;font-weight:700;padding:9px 14px;border-radius:999px;border:1px solid rgba(139,92,246,.35);background:rgba(0,0,0,.45);color:#cfc4ee;cursor:pointer;transition:all .2s}
.chip:hover{border-color:#a78bfa;color:#fff}
.chip.on{background:linear-gradient(100deg,#5b2bb3,var(--acc));border-color:transparent;color:#fff;box-shadow:0 6px 16px rgba(124,58,237,.4)}
.amt-input{font-size:24px;font-weight:700;padding:14px 16px}
.drop{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;min-height:120px;padding:16px;text-align:center;cursor:pointer;position:relative;overflow:hidden;
border-radius:16px;border:1.5px dashed rgba(167,139,250,.55);background:rgba(0,0,0,.4);color:#b9a6ee;transition:border-color .2s,background .2s}
.drop:hover{border-color:#c4a7ff;background:rgba(139,92,246,.1)}
.drop input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%;padding:0}
.drop svg{color:#a78bfa}
.drop b{color:#fff;font-size:15px;display:block}
.drop small{color:#8f84b4;display:block}
.drop img{display:none;max-height:150px;max-width:100%;border-radius:12px;border:1px solid rgba(167,139,250,.4)}
.drop.has img{display:block}.drop.has .drop-t{display:none}
.tcard{border-radius:16px;padding:13px 14px;margin:10px 0;background:rgba(0,0,0,.42);border:1px solid rgba(139,92,246,.22);border-left:4px solid var(--acc)}
.tcard.st-pending{border-left-color:#f59e0b}.tcard.st-approved{border-left-color:#22c55e}.tcard.st-rejected{border-left-color:#ff3b5c}
.tc-top{display:flex;align-items:center;gap:12px}
.tc-av{flex:0 0 auto;width:40px;height:40px;border-radius:13px;display:grid;place-items:center;font-weight:700;color:#fff;background:linear-gradient(145deg,#b45cff,var(--acc2))}
.tc-main{flex:1;min-width:0}.tc-main b{display:block;color:#fff;font-size:16px;word-break:break-word}
.tc-amt{font-size:18px;font-weight:700;color:#fff;text-align:right;white-space:nowrap}
.badge{display:inline-block;font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;padding:3px 10px;border-radius:999px}
.badge.pending{background:rgba(245,158,11,.15);color:#fbbf24;border:1px solid rgba(245,158,11,.45)}
.badge.approved{background:rgba(34,197,94,.14);color:#4ade80;border:1px solid rgba(34,197,94,.45)}
.badge.rejected{background:rgba(255,59,92,.14);color:#ff8ea0;border:1px solid rgba(255,59,92,.45)}
.tc-meta{margin-top:8px;font-size:13px;color:#a99dd0;word-break:break-word}
.tc-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.tc-actions .btn{flex:1;min-width:110px;padding:10px 12px}
.sec-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.sec-head h2{margin:0}
.count-dot{display:inline-grid;place-items:center;min-width:22px;height:22px;padding:0 6px;border-radius:999px;background:#f59e0b;color:#1a1000;font-size:12px;font-weight:700;margin-left:8px}

/* analytics */
.range{display:flex;gap:6px;flex-wrap:wrap}
.range .chip{margin:0;padding:7px 12px;font-size:13px}
.an-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-bottom:12px}
.an-card{border-radius:16px;padding:13px 14px;background:radial-gradient(100% 90% at 0% 0%,rgba(139,92,246,.2),transparent 55%),linear-gradient(180deg,#0d0818,#06030c);border:1px solid rgba(139,92,246,.35)}
.an-card small{display:block;font-size:11px;letter-spacing:1.4px;text-transform:uppercase;color:#9b90c0;font-weight:600}
.an-card b{display:block;font-size:21px;color:#fff;margin-top:3px;word-break:break-word}
.an-card span{display:block;font-size:12px;color:#8f84b4;margin-top:2px}
.an-card.good b{color:#4ade80}.an-card.warn b{color:#fbbf24}
#anBody.loading{opacity:.5;transition:opacity .2s}
.chart-cap{font-size:14px;color:#cfc4ee;min-height:22px;margin:2px 0 8px}
.chart-cap b{color:#fff}
svg.chart{width:100%;height:auto;display:block;overflow:visible}
svg.chart .bar{fill:url(#barg);cursor:pointer;transition:opacity .15s}
svg.chart .bar:hover,svg.chart .bar.sel{fill:#c4a7ff}
svg.chart text{fill:#8f84b4;font-size:9px;font-family:inherit}
svg.chart line{stroke:rgba(139,92,246,.18);stroke-width:1}
.hbar{margin:11px 0}
.hbar-top{display:flex;justify-content:space-between;gap:10px;font-size:14px;color:#efe9ff}
.hbar-top span:last-child{color:#cfc4ee;white-space:nowrap}
.hbar-track{height:9px;border-radius:999px;background:rgba(139,92,246,.14);margin-top:5px;overflow:hidden}
.hbar-fill{height:100%;border-radius:999px;background:linear-gradient(90deg,#5b2bb3,#a78bfa)}
.feed-item{display:flex;gap:11px;align-items:flex-start;padding:10px 0;border-bottom:1px solid rgba(139,92,246,.12)}
.feed-item:last-child{border-bottom:0}
.feed-ic{flex:0 0 auto;width:34px;height:34px;border-radius:11px;display:grid;place-items:center;font-size:16px;background:rgba(139,92,246,.16);border:1px solid rgba(139,92,246,.3)}
.feed-main{flex:1;min-width:0;font-size:14px;color:#efe9ff;word-break:break-word}
.feed-main small{display:block;color:#8f84b4;font-size:12px}
.feed-amt{font-weight:700;white-space:nowrap;font-size:14px}
.online-chip{display:inline-flex;align-items:center;gap:7px;padding:6px 12px;margin:4px 6px 0 0;border-radius:999px;font-size:14px;color:#dff7e7;background:rgba(34,197,94,.1);border:1px solid rgba(34,197,94,.4)}
.online-chip::before{content:"";width:8px;height:8px;border-radius:50%;background:#22c55e;box-shadow:0 0 8px #22c55e}
@media(min-width:760px){.an-grid{grid-template-columns:repeat(4,1fr)}}
.hook-row{margin-bottom:16px}
.hook-row .btn{margin-top:8px}
.auth-tabs{display:flex;gap:8px;margin:14px 0 6px}
.auth-tab{flex:1;padding:10px;border-radius:12px;border:1px solid var(--line);background:transparent;color:#efe9ff;font-weight:700;cursor:pointer}
.auth-tab.active{background:linear-gradient(90deg,#7c3aed,#a855f7);border-color:transparent}
.profile-head{display:flex;align-items:center;gap:14px;margin-bottom:14px}
.profile-head .avatar{width:72px;height:72px;font-size:28px}

/* ===== login portal (matches the reference screen) ===== */
.lx-screen{position:fixed;inset:0;z-index:20;display:grid;place-items:center;padding:16px;
  background:radial-gradient(ellipse 80% 42% at 50% 0%,rgba(139,92,246,.22),transparent 70%),var(--bg);transition:opacity .35s ease}
.lx-screen.leaving{opacity:0}
.lx-card{position:relative;width:min(86vw,380px);padding:1px;border-radius:22px;
  
  background:linear-gradient(160deg,var(--acc2),var(--acc) 45%,var(--line) 80%,var(--acc2));box-shadow:0 0 40px rgba(139,92,246,.25)}
.lx-inner{position:relative;padding:30px 24px 22px;
  border-radius:22px;
  background:radial-gradient(120% 60% at 50% 0%,rgba(139,92,246,.28),transparent 70%),linear-gradient(180deg,var(--panel),var(--bg));border-radius:21px}
.lx-corner{position:absolute;top:14px;right:16px;border-radius:999px !important;font-family:Rajdhani,sans-serif;font-size:12px;font-weight:700;letter-spacing:1.5px;
  color:var(--txt);background:rgba(139,92,246,.18);border:1px solid rgba(167,139,250,.7);border-radius:8px;padding:7px 12px;cursor:pointer}
.lx-corner:hover{background:rgba(139,92,246,.35)}
.lx-eye{font-family:Rajdhani,sans-serif;font-size:11px;font-weight:700;letter-spacing:3.4px;color:var(--mut);text-align:center;margin-top:20px}
.lx-title{font-family:Orbitron,Rajdhani,sans-serif;font-weight:800;font-size:clamp(22px,7vw,28px);line-height:1.12;color:var(--txt);text-align:center;margin:12px 0 0;letter-spacing:1px}
.lx-mode{font-family:Orbitron,sans-serif;font-weight:800;font-size:clamp(24px,8vw,30px);color:var(--acc);text-align:center;letter-spacing:2px;margin-top:4px;text-shadow:0 0 18px rgba(139,92,246,.55)}
.lx-rule{width:60%;height:2px;margin:14px auto 22px;background:linear-gradient(90deg,transparent,var(--acc),transparent);box-shadow:0 0 12px var(--acc)}
.lx-field{margin-bottom:14px}
.lx-card input{height:50px;font-family:Rajdhani,sans-serif;font-size:16px;font-weight:500;color:var(--txt);background:rgba(0,0,0,.35);
  border:1px solid var(--line);border-radius:14px;padding:0 16px;box-shadow:none;margin:0}
.lx-card input::placeholder{color:var(--mut);opacity:1}
.lx-card input:focus{border-color:var(--acc);box-shadow:0 0 0 3px rgba(139,92,246,.25)}
.lx-btn{display:block;width:100%;height:56px;margin-top:6px;border:0;border-radius:14px;cursor:pointer;
  background:linear-gradient(90deg,var(--acc),var(--acc2));color:#fff;font-family:Orbitron,sans-serif;font-weight:800;font-size:16px;letter-spacing:2px;
  box-shadow:0 0 22px rgba(139,92,246,.45)}
.lx-btn:disabled{opacity:.6;cursor:wait}
.lx-links{display:flex;justify-content:center;align-items:center;gap:10px;flex-wrap:wrap;margin-top:24px;padding-top:16px;
  border-top:1px solid var(--line);font-family:Rajdhani,sans-serif;font-size:13px;font-weight:600;color:var(--mut)}
.lx-links a{color:var(--txt);text-decoration:none}
.lx-links a:hover{color:var(--acc2);text-decoration:underline}
.lx-links span{color:var(--mut)}
.md-stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.md-card{background:rgba(0,0,0,.25);border:1px solid var(--line);border-radius:12px;padding:10px}
.md-card span{display:block;font-size:11px;color:var(--mut);letter-spacing:.4px}
.md-card b{font-size:15px;color:var(--txt)}
.md-bars{display:flex;align-items:flex-end;gap:6px;height:130px;padding-top:6px}
.md-bar{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:4px;min-width:0}
.md-bar i{display:block;width:100%;border-radius:8px 8px 3px 3px;background:linear-gradient(180deg,var(--acc2),var(--acc))}
.md-bar em{font-style:normal;font-size:9px;color:var(--mut);white-space:nowrap}
.md-bar small{font-size:10px;color:var(--mut)}
.md-filter{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.md-f{padding:6px 10px;font-size:12px}
.md-row{display:flex;justify-content:space-between;gap:10px;padding:10px 0;border-bottom:1px solid var(--line)}
.md-row small{display:block;color:var(--mut);font-size:11px}
.md-amt{font-weight:700;text-align:right;white-space:nowrap;font-size:14px}
.md-pos{color:var(--ok)}
.md-neg{color:var(--red)}
.settings-menu .mi{font-size:13px!important;padding:8px 10px!important;gap:10px!important;margin:2px 0!important}
.settings-menu .mi svg{width:16px;height:16px}
.settings-menu .drawer-section{font-size:10px!important;margin:12px 6px 4px!important}
#nav button{font-size:11px!important;padding:6px 10px!important}
.ffg-card{display:grid;grid-template-columns:1fr 1.1fr;gap:12px;align-items:center;padding:14px;border:1px solid rgba(139,92,246,.45);border-radius:16px;margin-bottom:14px}
.ffg-info{display:grid;gap:5px;font-size:.92rem}
.ffg-title{font-weight:800;font-size:1.05rem}
.ffg-status{font-weight:700}
.ffg-status .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:#64748b}
.ffg-status.on .dot{background:#22c55e;box-shadow:0 0 8px #22c55e}
.ffg-status.off{color:#f87171}
.ffg-glory{font-weight:700}
.ffg-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.ffg-actions .btn{width:100%}
.ffg-details{grid-column:1/-1;display:none;padding:10px;border-radius:12px;background:rgba(0,0,0,.25)}
.ffg-details.open{display:block}
@media (max-width:480px){.ffg-card{grid-template-columns:1fr}}
.gg-map-head{display:flex;justify-content:space-between;font-size:.78rem;letter-spacing:.12em;color:#c4b5fd;margin:4px 2px 12px}
.gg-card{border:1px solid rgba(139,92,246,.55);border-radius:20px;padding:16px;margin-bottom:16px;background:linear-gradient(160deg,#1f1140,#0d0820 70%);box-shadow:0 0 24px rgba(124,58,237,.25)}
.gg-head{display:flex;gap:12px;align-items:center;margin-bottom:12px}
.gg-avatar{min-width:64px;height:64px;border-radius:16px;display:grid;place-items:center;background:linear-gradient(135deg,#7c3aed,#4c1d95);font-weight:800;color:#fff}
.gg-clan{font-size:1.2rem;font-weight:800;color:#f5f3ff;letter-spacing:.04em}
.gg-sub{font-size:.8rem;color:#a78bfa;font-family:monospace}
.gg-kpis,.gg-stats,.gg-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.gg-stats{grid-template-columns:repeat(3,1fr)}
.gg-card .gg-kpis>div,.gg-card .gg-stats>div,.gg-card .gg-grid>div,.gg-card .gg-grp-head>div{background:rgba(255,255,255,.04);border:1px solid rgba(167,139,250,.25);border-radius:14px;padding:10px;min-width:0}
.gg-card small{display:block;color:#a78bfa;font-size:.7rem;letter-spacing:.08em;text-transform:uppercase}
.gg-card b{display:block;font-size:1.05rem;color:#ede9fe;margin-top:4px;word-break:break-all}
.gg-sec{margin:14px 0 8px;color:#c4b5fd;font-weight:700}
.gg-group{border:1px solid rgba(139,92,246,.5);border-radius:16px;padding:12px;background:rgba(10,6,25,.6)}
.gg-grp-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.gg-grp-head>div{flex:1;min-width:90px}
.gg-pill{padding:6px 12px;border-radius:999px;font-weight:700;font-size:.8rem;border:1px solid #22c55e;color:#4ade80;background:rgba(34,197,94,.1)}
.gg-pill.off{border-color:#f87171;color:#f87171;background:rgba(248,113,113,.1)}
.gg-btns{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
.gg-btns .btn{width:100%}
.gg-del{color:#f87171!important}
.gg-details{display:none;margin-top:10px}
.gg-details.open{display:block}
.gg-tbl{overflow-x:auto}
.gg-tbl table{width:100%;border-collapse:collapse;font-size:.85rem}
.gg-tbl th{color:#a78bfa;text-align:left;padding:6px;border-bottom:1px solid rgba(167,139,250,.3)}
.gg-tbl td{padding:8px 6px;border-bottom:1px solid rgba(255,255,255,.06);color:#ede9fe}
@media (max-width:480px){.gg-stats{grid-template-columns:1fr 1fr}.gg-btns,.gg-grid{grid-template-columns:1fr 1fr}}
.gg-card{background:linear-gradient(160deg,#0b0618,#040208 70%);border-color:rgba(124,58,237,.45)}
.gg-card.on{animation:ggPulse 3s ease-in-out infinite}
@keyframes ggPulse{0%,100%{box-shadow:0 0 0 rgba(124,58,237,0)}50%{box-shadow:0 0 22px rgba(124,58,237,.4)}}
@keyframes ggBlink{0%,100%{opacity:1}50%{opacity:.15}}
@keyframes ggRun{0%{background-position:0 0}100%{background-position:200% 0}}
@keyframes ggShim{0%{transform:translateX(-100%)}100%{transform:translateX(100%)}}
.gg-dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#22c55e;margin-right:6px;vertical-align:middle;animation:ggBlink 1.2s infinite}
.gg-pill.off .gg-dot{background:#f87171;animation:none}
.gg-runline{height:4px;border-radius:4px;margin:12px 0;background:linear-gradient(90deg,transparent,#a78bfa,#22c55e,#a78bfa,transparent);background-size:200% 100%;animation:ggRun 2s linear infinite}
.gg-head{align-items:center}
.gg-logo{width:64px;height:64px;display:grid;place-items:center;border-radius:16px;background:rgba(124,58,237,.18);flex-shrink:0}
.gg-namebox{min-width:0}
.gg-clan{font-size:1.15rem;font-weight:800;color:#f5f3ff;letter-spacing:.03em}
.gg-lv{font-size:.7rem;color:#fbbf24;border:1px solid #fbbf24;border-radius:6px;padding:1px 6px;margin-left:4px}
.gg-idrow{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:4px}
.gg-copy{margin-left:6px;padding:3px 10px;border-radius:8px;border:1px solid #a78bfa;background:transparent;color:#ddd6fe;font-size:.75rem;cursor:pointer}
.gg-details{display:block!important;max-height:0;overflow:hidden;opacity:0;transition:max-height .45s ease,opacity .3s ease,margin .3s}
.gg-details.open{max-height:1600px;opacity:1;margin-top:10px}
.gg-loading{position:relative;overflow:hidden;display:grid;gap:8px;padding:12px;border-radius:14px;background:rgba(255,255,255,.03)}
.gg-loading span{display:block;height:14px;border-radius:8px;background:rgba(167,139,250,.18)}
.gg-loading::after{content:"";position:absolute;inset:0;background:linear-gradient(90deg,transparent,rgba(196,181,253,.22),transparent);animation:ggShim 1.4s infinite}
.gg-chips{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.gg-chip{border:1px solid rgba(167,139,250,.35);border-radius:12px;padding:8px 10px;background:rgba(255,255,255,.03);min-width:0}
.gg-chip b{display:block;font-size:.9rem;word-break:break-all;margin:0}
.gg-chip small{display:block;font-size:.65rem;color:#a78bfa;margin-top:2px;text-transform:none;letter-spacing:0}
@media (max-width:480px){.gg-chips{grid-template-columns:1fr}}
.gg-card{position:relative;background:linear-gradient(160deg,#1a1a1a,#0f0f10);border:1px solid rgba(245,158,11,.35);border-radius:18px;padding:16px;margin-bottom:16px}
.gg-card.on{animation:none}
.gg-super{position:absolute;top:0;right:0;background:linear-gradient(90deg,#f59e0b,#fbbf24);color:#1a1200;font-weight:800;font-size:.72rem;padding:5px 12px;border-radius:0 16px 0 12px}
.gg-top{display:flex;gap:14px;align-items:flex-start;margin-top:6px}
.gg-avatar-box{position:relative;width:76px;height:76px;border-radius:12px;background:#262626;display:grid;place-items:center;font-weight:800;font-size:1.3rem;color:#fde68a;flex-shrink:0;overflow:hidden}
.gg-lvl{position:absolute;left:0;right:0;bottom:0;text-align:center;font-size:.68rem;background:rgba(0,0,0,.8);color:#fff;padding:2px 0}
.gg-clan{font-size:1.25rem;font-weight:800;color:#e5e7eb;letter-spacing:.03em}
.gg-sub{font-size:.78rem;color:#9ca3af;font-family:monospace;margin-top:4px}
.gg-copyrow{margin-top:6px}
.gg-copy{padding:3px 10px;border-radius:8px;border:1px solid #9ca3af;background:transparent;color:#e5e7eb;font-size:.72rem;cursor:pointer}
.gg-label{font-size:.72rem;color:#9ca3af;margin-top:10px}
.gg-big{font-size:1.6rem;font-weight:800;color:#f3f4f6}
.gg-card .gg-stats{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:14px}
.gg-card .gg-stats>div{text-align:left}
.gg-link{position:relative;display:grid;grid-template-columns:1fr 1fr;gap:56px;align-items:center;margin:16px 0;padding:12px;border:1px solid #2d2d2d;border-radius:16px}
.gg-box{border:1px solid #3a3a3a;border-radius:12px;padding:12px;background:#171717;min-width:0}
.gg-box.run{border-color:rgba(34,197,94,.5)}
.gg-box small,.gg-card small{display:block;color:#9ca3af;font-size:.68rem;letter-spacing:.06em;text-transform:uppercase}
.gg-box b{display:block;color:#f3f4f6;margin:3px 0 8px;word-break:break-all}
.gg-gl{font-size:1.05rem;color:#86efac;font-weight:700}
.gg-conn{position:absolute;left:50%;top:50%;width:44px;height:2px;transform:translate(-50%,-50%);background:repeating-linear-gradient(90deg,#22c55e 0 6px,transparent 6px 12px);background-size:24px 2px;animation:ggRtl .8s linear infinite}
@keyframes ggRtl{from{background-position:0 0}to{background-position:-24px 0}}
.gg-dot{animation:none}
.gg-runline{display:none}
.gg-loading::after{display:none}
.gg-cap{display:flex;justify-content:space-between;font-size:.85rem;color:#9ca3af;margin:4px 2px 6px}
.gg-capbar{height:6px;border-radius:6px;background:#262626;overflow:hidden;margin-bottom:14px}
.gg-capbar i{display:block;height:100%;background:#f59e0b}
.gg-card .gg-group{border:1px solid #2d2d2d;background:#141414}
.gg-card .gg-grp-head b{color:#f3f4f6}
.gg-card .gg-chip{background:#171717;border-color:#3a3a3a}
.gg-card .gg-btns .btn{background:#1c1c1c;border-color:#3a3a3a}
</style></head>
<body>
<section class="lx-screen" id="loginScreen"><div class="lx-card"><div class="lx-inner">
<button type="button" class="lx-corner" id="authCorner" onclick="authTab(authMode==='login'?'register':'login')">REGISTER</button>
<div class="lx-eye">FREE FIRE KEYS · RESELLER PORTAL</div>
<h1 class="lx-title">RESELLER<br>DASHBOARD</h1>
<div class="lx-mode" id="loginMode">LOGIN</div>
<div class="lx-rule"></div>
<form id="loginForm">
<div class="lx-field"><input id="loginName" autocomplete="username" required placeholder="Username"></div>
<div class="lx-field"><input id="loginPass" type="password" autocomplete="current-password" required placeholder="Password"></div>
<button class="lx-btn" id="loginSubmit" type="submit">SIGN IN →</button>
<div class="login-loading" id="loginLoading" role="status" aria-live="polite"><span class="login-spinner" aria-hidden="true"></span><span>PLEASE WAIT...</span></div>
</form>
<form id="registerForm" class="hidden">
<div class="lx-field"><input id="regName" autocomplete="username" required maxlength="30" placeholder="Username"></div>
<div class="lx-field"><input id="regEmail" type="email" autocomplete="email" required maxlength="120" placeholder="Email"></div>
<div class="lx-field"><input id="regPass" type="password" autocomplete="new-password" required minlength="6" maxlength="64" placeholder="Password (min 6 characters)"></div>
<div class="lx-field"><input id="regPass2" type="password" autocomplete="new-password" required minlength="6" maxlength="64" placeholder="Confirm password"></div>
<button class="lx-btn" id="regSubmit" type="submit">CREATE ACCOUNT →</button>
</form>
<div class="lx-links"><a href="#" data-doc="terms">Terms of Service</a><span>·</span><a href="#" data-doc="privacy">Privacy Policy</a><span>·</span><a href="#" data-doc="returns">Returns</a></div>
</div></div></section>

<div class="app" id="app" style="display:none"><div class="wrap">
<header class="topbar">
<div class="brandbox"><div class="logo-tile"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12l4 6-10 13L2 9Z"/><path d="M11 3 8 9l4 13 4-13-3-6"/><path d="M2 9h20"/></svg></div><div class="brandtxt"><div class="brand-title" id="panelTitle">Seller Panel</div><div class="brand-sub">Premium License</div></div></div>
<div class="headright" style="flex-wrap:nowrap">
<div class="balance-pill" title="Wallet" onclick="if(current&&(current.role==='reseller'||current.role==='customer'))showPage('topup')"><b id="balance">Rs 0</b></div>
<button class="settings-trigger" id="settingsToggle" type="button" aria-label="Open menu" title="Menu" onclick="toggleSettingsMenu()"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
</div>
</header>

<div class="mykeys-menu" id="myKeysMenu">
<div class="mykeys-head"><b>My keys</b><div class="mykeys-actions"><button class="btn primary" onclick="copyAllMyKeys()">Copy all</button><button class="btn" onclick="toggleMyKeysMenu(false)">Close</button></div></div>
<div id="myKeysDropdownList"></div>
</div>

<div class="settings-backdrop" id="settingsBackdrop" onclick="toggleSettingsMenu(false)"></div>
<aside class="settings-menu" id="settingsMenu" aria-label="Dashboard menu">
<div class="drawer-head"><div class="drawer-user"><div class="avatar" id="drawerAvatar">S</div><div><b id="drawerName">—</b><span class="role-badge" id="drawerRole">RESELLER</span></div></div><button class="drawer-close" type="button" aria-label="Close menu" onclick="toggleSettingsMenu(false)"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
<div class="drawer-balance"><span>Wallet balance</span><b id="drawerBalance">Rs 0</b></div>
<div class="cur-wrap"><span>Currency</span><div class="cur-seg"><button type="button" data-cur="LKR">Rs · LKR</button><button type="button" data-cur="USD">$ · USD</button></div></div>
<div class="drawer-section">Main</div>
<button class="mi" data-page="gloryshop"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2 4 6v6c0 5 3.5 8.5 8 10 4.5-1.5 8-5 8-10V6z"/><path d="m9 12 2 2 4-4"/></svg><span>Glory FF Pro</span></button>
<button class="mi" data-page="likes"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8z"/></svg><span>Likes</span></button>
<button class="mi "  data-page="generator"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg><span>Generate Keys</span></button>
<button class="mi " id="myKeysSettingsBtn" data-page="keys"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5"/></svg><span data-res="My Keys" data-adm="All Sold Keys">My Keys</span></button>
<button class="mi " data-page="vps"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><path d="M7 7h.01M7 17h.01"/></svg><span>VPS</span></button>
<button class="mi admin-only" data-page="ffglory"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2 4 6v6c0 5 3.5 8.5 8 10 4.5-1.5 8-5 8-10V6z"/><path d="m9 12 2 2 4-4"/></svg><span>Glory Admin Panel</span></button><div class="drawer-section">Wallet &amp; Help</div>
<button class="mi "  data-page="topup"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/></svg><span data-res="Wallet / Top Up" data-adm="Top-up Requests">Wallet / Top Up</span></button>
<button class="mi admin-only" data-page="likesadmin"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18"/><path d="M7 14l4-4 3 3 5-6"/></svg><span>Likes Admin</span></button>
<button class="mi "  data-page="support"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg><span data-res="Customer Support" data-adm="Support Inbox">Customer Support</span></button>
<button class="mi "  data-page="downloads"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg><span data-res="Downloads" data-adm="Manage Downloads">Downloads</span></button>
<button class="mi"  data-page="mydash"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/></svg><span>My Dashboard</span></button>
<button class="mi"  data-page="profile"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg><span>My Profile</span></button>
<div class="drawer-section staff-only">Admin controls</div>
<button class="mi admin-only" data-page="analytics"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18"/><path d="M7 15v3"/><path d="M12 9v9"/><path d="M17 5v13"/></svg><span>Analytics</span></button>
<button class="mi admin-only" data-page="discord"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg><span>Discord Alerts</span></button>
<button class="mi reseller-only" data-page="subres"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M19 8v6M22 11h-6"/></svg><span>Sub-Resellers</span></button>
<button class="mi admin-only" data-page="accounts"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="9" cy="7" r="4"/><path d="M2 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2"/><path d="M16 3.1a4 4 0 0 1 0 7.8M22 21v-2a4 4 0 0 0-3-3.9"/></svg><span>All Accounts</span></button>
<button class="mi admin-only"  data-page="transactions"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m8 3-4 4 4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/></svg><span>Transactions</span></button>
<button class="mi staff-only"  data-page="stock"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"/><path d="M12 22V12"/><path d="m3.3 7 8.7 5 8.7-5"/></svg><span>Stock &amp; Products</span></button>
<button class="mi staff-only"  data-page="admin"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/></svg><span>Admins, Resellers &amp; Pricing</span></button>
<button class="mi admin-only"  data-page="backup"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/></svg><span>Backup / Restore</span></button>
<div class="drawer-section admin-only">System</div>
<button class="mi admin-only" id="maintSwitch" type="button" onclick="toggleMaintenance()"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg><span>Maintenance</span><em class="state"><b id="maintState">OFF</b></em><i class="tog"></i></button>
<button class="mi logout" type="button" onclick="logout()"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/></svg><span>Logout</span></button>
</aside>

<section class="page" id="gloryshop">
<div class="panel"><div class="sec-head"><h2>FFGlory Store</h2><button class="btn" onclick="loadGloryStore()">Refresh</button></div>
<div class="notice">Buy a Glory group using your dashboard wallet. The admin's FFGlory credit balance is private. Your wallet is charged only after a confirmed launch.</div>
<div class="stats"><div class="stat"><small>My wallet</small><strong id="gloryWallet">—</strong></div><div class="stat"><small>Available regions</small><strong id="gloryRegionCount">—</strong></div></div>
<div id="gloryStoreStatus" class="muted">Loading…</div><div id="gloryStoreCards"></div></div>
<div class="panel"><h2>Buy Glory</h2><div class="field"><label>Region</label><select id="gloryBuyRegion"></select></div><div class="field"><label>Clan ID</label><input id="gloryBuyClan" maxlength="40" placeholder="Enter clan ID"></div><div id="gloryBuyPrice" class="muted">Choose a region.</div><button class="btn primary wide" onclick="buyGloryGroup()">Buy & Launch</button><div id="gloryBuyMsg" class="muted"></div></div>
<div class="panel"><div class="sec-head"><h2>My Glory Orders</h2><button class="btn" onclick="loadGloryOrders()">Refresh</button></div><div id="gloryMyOrders" class="muted">Loading…</div></div>
<div class="panel"><div class="sec-head"><h2>My Group Activity & History</h2><button class="btn" onclick="loadGloryActivity()">Refresh</button></div><div id="gloryMyActivity" class="muted">Loading activity…</div></div>
</section>
<section class="page" id="ffglory">
<div class="panel">
 <div class="sec-head"><h2>FFGlory Panel</h2><button class="btn" type="button" onclick="loadFFGlory()">Refresh</button></div>
 <div class="notice">Connected to the FFGlory account configured on the server. This section is admin-only because actions use the account's shared FFGlory credits.</div>
 <div id="ffgStatus" class="muted">Loading FFGlory account…</div>
 <div class="stats" style="margin-top:12px">
  <div class="stat"><small>Basic credits</small><strong id="ffgBasic">—</strong></div>
  <div class="stat"><small>Premium credits</small><strong id="ffgPremium">—</strong></div>
  <div class="stat"><small>Max groups</small><strong id="ffgMax">—</strong></div>
 </div>
</div>
<div class="panel">
 <h2>Launch Glory Group</h2>
 <div class="field"><label>Region</label><select id="ffgRegion"><option value="">Load regions first</option></select></div>
 <div class="field"><label>Clan ID</label><input id="ffgClan" inputmode="numeric" placeholder="Enter Free Fire clan ID"></div>
 <button class="btn primary wide" type="button" onclick="launchFFGloryGroup()">Launch group</button>
 <div class="muted" id="ffgLaunchMsg" style="margin-top:8px"></div>
</div>
<div class="panel">
 <div class="sec-head"><h2>My Glory Groups</h2><button class="btn" type="button" onclick="loadFFGlory()">Refresh groups</button></div>
 <div id="ffgGroups" class="muted">No data loaded.</div>
</div>
<div class="panel">
 <div class="sec-head"><h2>All Reseller Groups & Client Details</h2><button class="btn" type="button" onclick="loadFFGlory()">Refresh status</button></div>
 <div class="notice">Live status is refreshed from FFGlory's List My Groups response. Green means active/running; red means stopped, disabled, deleted, or not reported active.</div>
 <div id="ffgResellerGroups" class="muted">Loading reseller groups…</div>
</div>
<div class="panel">
 <div class="sec-head"><h2>All Group Activity & History</h2><button class="btn" type="button" onclick="loadFFGlory()">Refresh logs</button></div>
 <div id="ffgActivity" class="muted">Loading activity…</div>
</div>
<div class="panel">
 <h2>Create Coupon</h2>
 <div class="grid">
  <div class="field"><label>Basic credits</label><input id="ffgCouponBasic" type="number" min="0" max="100" value="1"></div>
  <div class="field"><label>Premium credits</label><input id="ffgCouponPremium" type="number" min="0" max="20" value="0"></div>
 </div>
 <button class="btn primary" type="button" onclick="createFFGloryCoupon()">Create coupon</button>
 <div class="muted" id="ffgCouponMsg" style="margin-top:8px"></div>
 <div id="ffgCoupons" style="margin-top:12px"></div>
</div>
<div class="panel admin-only"><div class="sec-head"><h2>Region maintenance notice</h2></div><div class="notice">Shown on the Glory store for that region. Leave the message empty to remove it. Use this when a region has no stock.</div><div class="field"><label>Region</label><select id="gloryNoticeRegion"></select></div><div class="field"><label>Message</label><input id="gloryNoticeText" maxlength="300" placeholder="e.g. Stock refilling, back soon"></div><button class="btn primary wide" type="button" onclick="saveGloryNotice()">Save notice</button><div class="muted" id="gloryNoticeMsg"></div></div>
<div class="panel admin-only"><div class="sec-head"><h2>Reseller Store Prices</h2><button class="btn" onclick="loadGloryAdminConfig()">Refresh</button></div><div class="notice">Set reseller prices in Rs and enable or disable regions. Upstream credit balances are shown only to admin.</div><div id="gloryAdminPrices" class="muted">Loading…</div><button class="btn primary wide" onclick="saveGloryAdminConfig()">Save Prices</button><div id="gloryAdminMsg" class="muted"></div><div id="gloryAdminBalance" class="muted"></div></div>
<div class="panel"><h2>Available Regions & Pricing</h2><div id="ffgPricing" class="muted">Loading…</div></div>
</section>

<section class="page active" id="generator">
<div class="panel">
<h2>Key Generator</h2>
<div class="field"><label>Product</label><div class="combo"><input id="productBox" class="combobox" placeholder="Select product" autocomplete="off"><div class="combo-list" id="productList"></div></div></div>
<div class="field"><label>Subscription type</label><div class="combo"><input id="durationBox" class="combobox" placeholder="Select product first" autocomplete="off" disabled><div class="combo-list" id="durationList"></div></div></div>
<div class="field" style="margin-bottom:0"><label>Quantity</label>
<div class="qty-row"><input id="quantity" type="number" min="1" max="20" value="1"><div class="totalsmall">Total <b id="totalSmall">—</b></div></div></div>
<button class="btn primary wide genbtn" id="genBtn" onclick="assignKeys()">Generate Keys</button>
<div class="notice" id="genMsg" style="display:none"></div>
</div>
<div class="panel hidden" id="purchasedPanel">
<div class="mykeys-head"><h2 style="margin:0">Keys from this purchase</h2><div class="mykeys-actions"><button class="btn primary" onclick="copyPurchased()">Copy all</button></div></div>
<div id="purchasedList"></div>
</div>
</section>

<section class="page" id="keys">
<div class="panel">
<div class="mykeys-head"><h2 style="margin:0" id="keysTitle">My Keys</h2><div class="mykeys-actions"><button class="btn primary" onclick="copyAllKeysPage()">Copy all</button></div></div>
<div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Key</th><th>Owner</th><th>Date</th><th></th></tr></thead>
<tbody id="myKeys"></tbody></table></div>
</div>
</section>

<section class="page" id="subres">
<div class="muted" id="subCurHint" style="margin:6px 2px"></div>
<div class="panel"><h2>Create a sub-reseller</h2><div class="field"><label>Username</label><input id="subName" maxlength="30" autocomplete="off"></div><div class="field"><label>Password (6-64 characters)</label><input id="subPass" type="password" autocomplete="new-password"></div><button class="btn primary wide" type="button" onclick="createSubreseller()">Create sub-reseller</button><div class="muted" id="subMsg"></div></div>
<div class="panel"><h2>Send money to a sub-reseller</h2><div class="notice">The money comes out of your wallet.</div><div class="field"><label>Sub-reseller</label><select id="subSendTo"></select></div><div class="field"><label>Amount (<span id="subAmtCur">$</span>)</label><input id="subSendAmt" type="number" min="0" step="0.01"></div><div class="field"><label>Note</label><input id="subSendNote" maxlength="120"></div><button class="btn primary wide" type="button" onclick="sendToSub()">Send money</button></div>
<div class="panel"><h2>Set a sub-reseller price</h2><div class="notice">You can only set prices for your sub-resellers, and never below your cost. Customer prices are not changed here.</div><div class="field"><label>Sub-reseller</label><select id="subPriceWho"></select></div><div class="field"><label>Item</label><select id="subPriceItem" onchange="subPriceFill()"></select></div><div class="field"><label>Price (<span id="subPriceCur">$</span>)</label><input id="subPriceAmt" type="number" min="0" step="0.01"></div><button class="btn primary wide" type="button" onclick="saveSubPrice()">Save price</button><div id="subPriceList" style="margin-top:12px"></div><div class="muted" id="subPriceMsg"></div></div>
<div class="panel"><h2>My sub-resellers</h2><div id="subList"></div></div>
</section>
<section class="page" id="accounts">
<div class="panel"><h2>All accounts</h2><div class="notice">Admins, resellers, sub-resellers and customers. Tap View for details.</div><div id="acctRows"></div></div>
<div class="panel" id="acctDetail" style="display:none"></div>
</section>
<section class="page" id="likes">
<div class="panel"><h2>Buy likes</h2><div class="notice">Choose the player UID, server, amount and time. 1 day is a one-time purchase. Longer times are a subscription: likes are sent every day at 04:00 BD time, and the full price is charged now.</div>
<div class="field"><label>Player UID</label><input id="likeUid" inputmode="numeric" maxlength="15" placeholder="7 to 15 digits" oninput="likesUpdateSummary()"></div>
<div class="mykeys-actions" style="margin:-4px 0 10px"><button class="btn" type="button" onclick="likesCheckId()">Check ID</button></div>
<div id="likeCheck" class="notice" style="display:none"></div>
<div class="field"><label>Amount</label><select id="likePack" onchange="likesUpdateSummary()"></select></div>
<div class="field"><label>Time</label><select id="likeDays" onchange="likesUpdateSummary()"></select></div>
<div id="likeSummary" class="notice"></div>
<button id="likeBuyBtn" data-likes-action class="btn primary wide" type="button" onclick="likesSubmit()">Buy likes</button><div class="muted" id="likeMsg"></div></div>
<div class="panel"><h2>Active subscriptions</h2><div id="likeSubs"></div></div>
<div class="panel"><h2>UID history</h2><div class="notice">Likes delivered to a UID, day by day. Days follow the 04:00 BD daily period.</div><div class="field"><label>Player UID</label><input id="histUid" inputmode="numeric" maxlength="15" placeholder="7 to 15 digits"></div><div class="field"><label>Days</label><select id="histDays"><option value="1">1 day</option><option value="7">7 days</option><option value="14">14 days</option><option value="30" selected>30 days</option></select></div><button class="btn primary wide" type="button" onclick="likesHistory()">Show history</button><div id="histOut" style="margin-top:12px"></div></div>
<div class="panel"><h2>My likes orders</h2><div id="likeOrders"></div></div>
</section>
<section class="page" id="likesadmin">
<div id="likesKpis" class="kpi-grid"></div>
<div class="panel"><h2>Likes — daily report</h2><div class="field"><label>Day</label><div class="mykeys-actions"><input id="likesDay" type="date"><button class="btn" type="button" onclick="loadLikesAdmin()">Show</button></div></div><div id="likesTotals" class="notice"></div><div id="likesAdminOrders"></div></div>
<div class="panel"><h2>Active subscriptions</h2><div id="likesAdminSubs"></div></div>
<div class="panel"><h2>API account and members</h2><div class="muted" id="likesApiInfo"></div></div>
<div class="panel"><h2>Likes prices by role</h2><div class="notice">Prices for customers, resellers and sub-resellers. Resellers cannot change these.</div><div id="lpTable"></div><button class="btn primary wide" type="button" onclick="saveLikesPrices()">Save prices and servers</button><div class="muted" id="lpMsg"></div></div>
</section>
<section class="page" id="transactions">
<div class="panel">
<div class="mykeys-head">
<div><h2 style="margin:0" id="txTitle">All transactions</h2><div class="muted" id="txSummary"></div></div>
<div class="mykeys-actions"><button class="btn" onclick="filterTx('')">Show all</button></div>
</div>
<div class="tablewrap"><table><thead><tr><th>Time</th><th>Account</th><th>Type</th><th>Product</th><th>Duration</th><th>Qty</th><th>Amount</th><th>By</th><th>Balance</th></tr></thead>
<tbody id="txRows"></tbody></table></div>
</div>
</section>

<section class="page" id="stock">
<div class="grid">
<div class="panel" data-perm="keys">
<h2>Add keys to stock</h2>
<div class="field"><label>Product</label><select id="stockProduct"></select></div>
<div class="field"><label>Subscription</label><select id="stockDuration"></select></div>
<div class="field"><label>Keys (one per line)</label><textarea id="stockInput"></textarea></div>
<button class="btn primary wide" onclick="addStock()">Add to stock</button>
<div class="stats" style="margin-top:12px">
<div class="stat"><small>Total</small><strong id="totalStock">0</strong></div>
<div class="stat"><small>Sold</small><strong id="assignedStock">0</strong></div>
<div class="stat"><small>Available</small><strong id="availableStock">0</strong></div>
</div>
</div>
<div class="panel"><h2>Stock by product</h2><div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Count</th></tr></thead><tbody id="stockRows"></tbody></table></div></div>
</div>
</section>

<section class="page" id="admin">
<div class="panel" data-perm="products"><h2>Products</h2>
<div class="field"><label>New product name</label><div style="display:flex;gap:8px"><input id="newProdName" style="flex:1" placeholder="Product name"><button class="btn primary" onclick="addProduct()">Add</button></div></div>
<div class="tablewrap"><table><thead><tr><th>Name (change and press Enter)</th><th></th></tr></thead><tbody id="prodAdminRows"></tbody></table></div>
</div>

<div class="panel" data-perm="subs"><h2>Product subscriptions &amp; prices</h2>
<div class="notice">Every product has its own subscriptions and prices. Pick a product, then add any time (hours, days, months...) with its price. Another product can have different times and different prices.</div>
<div class="field"><label>Product</label><select id="ppProduct"></select></div>
<div class="field"><label data-curlabel="Add subscription (time + unit + price in %c)">Add subscription (time + unit + price)</label>
<div style="display:flex;gap:8px;flex-wrap:wrap"><input id="newDurAmt" type="number" min="1" max="9999" value="1" style="flex:1;min-width:70px"><select id="newDurUnit" style="flex:1;min-width:90px"></select><input id="ppPrice" type="number" min="0" step="0.01" placeholder="Price" style="flex:1;min-width:90px"></div><div class="muted" id="ppPricePreview" style="margin-top:6px"></div></div>
<button class="btn primary wide" onclick="addProductSub()">Add subscription</button>
<div class="tablewrap" style="margin-top:12px"><table><thead><tr><th>Subscription</th><th data-curlabel="Price (%c) - change and press Enter">Price - change and press Enter</th><th></th></tr></thead><tbody id="ppRows"></tbody></table></div>
</div>

<div class="panel hidden" id="resellerDetail"></div>
<div class="panel" data-perm="resellers"><h2>Accounts</h2>
<div class="stats">
<div class="stat"><small>Logins</small><strong id="resellerCount">0</strong></div>
<div class="stat"><small>Total balance</small><strong id="resellerCoins">Rs 0</strong></div>
<div class="stat"><small>Stock</small><strong id="adminStockCount">0</strong></div>
</div>
<div class="tablewrap"><table><thead><tr><th>Username (click to open details)</th><th>Balance</th><th></th></tr></thead><tbody id="resellerRows"></tbody></table></div>
</div>

<div class="grid">
<div class="panel" data-perm="resellers"><h2>Create reseller login</h2>
<div class="field"><label>Username</label><input id="newResellerName"></div>
<div class="field"><label>Password</label><input id="newResellerPass" type="password"></div>
<div class="field"><label data-curlabel="Starting balance (%c)">Starting balance</label><input id="newResellerCoins" type="number" min="0" step="0.01" value="0"></div>
<button class="btn primary wide" onclick="createReseller()">Create login</button>
</div>
<div class="panel" data-perm="balance"><h2>Add / remove balance</h2>
<div class="field"><label>Account</label><select id="coinReseller"></select></div>
<div class="field"><label data-curlabel="Amount (%c)">Amount</label><input id="coinAmount" type="number" min="0.01" step="0.01"></div>
<div class="field"><label>Note (optional)</label><input id="coinNote" placeholder="e.g. Bank transfer"></div>
<div style="display:flex;gap:8px"><button class="btn primary" style="flex:1" onclick="changeCoins('add')">Add</button><button class="btn danger" style="flex:1" onclick="changeCoins('remove')">Remove</button></div>
</div>
</div>

<div class="grid">
<div class="panel" data-perm="prices"><h2>Individual pricing</h2>
<div class="field"><label>Reseller</label><select id="priceReseller"></select></div>
<div class="field"><label>Product</label><select id="priceProduct"></select></div>
<div class="field"><label>Subscription</label><select id="priceDurationAdmin"></select></div>
<div class="field"><label data-curlabel="Product price (%c)">Product price</label><div style="display:flex;gap:8px"><input id="priceAmount" type="number" min="0" step="0.01" placeholder="Enter price"></div><div class="muted" id="priceAmountPreview" style="margin-top:6px"></div></div>
<button class="btn primary wide" onclick="saveIndividualPrice()">Save price</button>
<div class="notice" id="priceList"></div>
</div>
<div class="panel admin-only"><h2>Admin account</h2>
<div class="field"><label>Username</label><input id="accName"></div>
<div class="field"><label>Current password</label><input id="accCur" type="password"></div>
<div class="field"><label>New password (optional)</label><input id="accNew" type="password"></div>
<button class="btn primary wide" onclick="saveAccount()">Save account</button>
<div class="muted" id="accMsg" style="margin-top:8px"></div>
</div>
</div>

<div class="grid">
<div class="panel admin-only"><h2>Create another admin login</h2>
<div class="field"><label>Admin username</label><input id="newAdminName" maxlength="60"></div>
<div class="field"><label>Role</label><select id="newAdminRole"><option value="admin">Admin (full access)</option><option value="financial">Financial admin (limited)</option></select></div><div class="field"><label>Password (at least 6 characters)</label><input id="newAdminPass" type="password"></div>
<button class="btn primary wide" onclick="createAdmin()">Create admin</button>
<div class="muted" id="adminCreateMsg" style="margin-top:8px"></div>
</div>
<div class="panel admin-only"><h2>Wallet and support settings</h2>
<div class="field"><label>Payment instructions shown to resellers</label><textarea id="adminPaymentInstructions" placeholder="Bank account / eZ Cash details and payment instructions"></textarea></div>
<div class="field"><label>Support email shown to resellers</label><input id="adminSupportEmail" type="email" placeholder="support@example.com"></div>
<button class="btn primary wide" onclick="savePortalSettings()">Save settings</button>
<div class="muted" id="portalSettingsMsg" style="margin-top:8px"></div>
</div>
</div>
<div class="panel admin-only"><h2>Change user role</h2><div class="notice">Switch a customer to reseller, or back. The user is signed out and signs in again to see the new view.</div>
<div class="field"><label>User</label><select id="roleUser"></select></div>
<div class="field"><label>New role</label><select id="roleNew"><option value="reseller">Reseller</option><option value="customer">Customer</option></select></div>
<button class="btn primary wide" type="button" onclick="changeRole()">Change role</button>
<div class="muted" id="roleMsg" style="margin-top:8px"></div></div>
<div class="panel admin-only"><h2>Financial admin permissions</h2><div class="notice">Choose what financial admins can do. Full admins always have access to everything.</div><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-products" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Products: add, rename, delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-subs" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Subscriptions &amp; prices: add, edit, delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-keys" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Keys: add to stock</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-resellers" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Reseller logins: create and delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-balance" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Reseller balances: add / remove</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-prices" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Individual reseller pricing</label><button class="btn primary wide" type="button" onclick="saveFinPerms()">Save permissions</button></div><div class="panel admin-only"><h2>Dashboard colours</h2><div class="notice">Only admins can change these. The new colours show for every user, including the login page.</div><div id="themeRows"></div><button class="btn primary wide" type="button" onclick="saveServerTheme()">Save colours for everyone</button><button class="btn wide" type="button" onclick="resetServerTheme()" style="margin-top:8px">Reset to default</button></div><div class="panel admin-only"><h2>Admin accounts</h2><div id="adminUsersRows"></div></div>
</section>

<section class="page" id="backup">
<div class="panel"><h2>Backup</h2>
<p class="muted" style="margin:0 0 12px">Download one file with all accounts, passwords, products, prices, stock, keys and transactions.</p>
<button class="btn primary" onclick="downloadBackup()">Download backup</button>
</div>
<div class="panel"><h2>Restore</h2>
<p class="muted" style="margin:0 0 12px">Choose a backup file. Its accounts, prices, stock and transactions are added back or updated.</p>
<div class="field"><input type="file" id="restoreFile" accept="application/json,.json,.gz,application/gzip"></div>
<button class="btn primary" onclick="restoreBackup()">Restore backup</button>
<div class="muted" id="restoreMsg" style="margin-top:10px"></div>
</div>
</section>

<section class="page" id="mydash">
<div class="panel">
<h2>My dashboard</h2><div class="muted" id="mdRole" style="margin-bottom:10px"></div>
<div class="md-stats">
<div class="md-card"><span>Spent this week</span><b id="mdWeek">—</b></div>
<div class="md-card"><span>Orders this week</span><b id="mdOrders">—</b></div>
<div class="md-card"><span>Total spent</span><b id="mdTotal">—</b></div>
<div class="md-card"><span>Top-ups added</span><b id="mdTopups">—</b></div>
<div class="md-card"><span>Pending top-ups</span><b id="mdPending">—</b></div>
<div class="md-card"><span>Wallet balance</span><b id="mdBal">—</b></div>
</div></div>
<div class="panel"><h2>Spending · last 7 days</h2><div class="md-bars" id="mdBars"></div></div>
<div class="panel"><h2>All activity</h2>
<div class="md-filter"><button class="btn md-f active" data-f="all">All</button><button class="btn md-f" data-f="spend">Spending</button><button class="btn md-f" data-f="topup">Top-ups</button><button class="btn md-f" data-f="refund">Refunds</button></div>
<div id="mdList"></div></div>
</section>
<section class="page" id="profile">
<div class="panel">
<h2>My profile</h2>
<div class="profile-head"><div class="avatar" id="profAvatarBig"></div><div><b id="profShowName" style="font-size:17px;color:#fff"></b><div class="muted" id="profShowRole"></div></div></div>
<div class="field"><label>Username</label><input id="profName" maxlength="30"></div>
<div class="field"><label>Email</label><input id="profEmail" type="email" maxlength="120" placeholder="you@example.com"></div>
<div class="field"><label>Profile picture</label>
<label class="drop" style="min-height:100px"><input id="profPic" type="file" accept="image/*" onchange="profFile()"><img id="profPreview" alt="Picture preview"><span class="drop-t"><b>Tap to choose a picture</b><small>Any image. It is resized automatically.</small></span></label>
<button class="btn" type="button" onclick="profRemovePic()" style="margin-top:8px">Remove picture</button></div>
</div>
<div class="panel"><h2>Change password</h2><div class="notice">Leave blank to keep your current password.</div>
<div class="field"><label>New password (at least 6 characters)</label><input id="profNew" type="password" autocomplete="new-password"></div></div>
<div class="panel"><h2>Confirm changes</h2>
<div class="field"><label>Current password</label><input id="profCur" type="password" autocomplete="current-password"></div>
<button class="btn primary wide" type="button" onclick="saveProfile()">Save profile</button>
<div class="muted" id="profMsg" style="margin-top:8px"></div></div>
</section>
<section class="page" id="account">
<div class="panel"><h2>Change my password</h2>
<div class="field"><label>Current password</label><input id="myCurPass" type="password"></div>
<div class="field"><label>New password (at least 6 characters)</label><input id="myNewPass" type="password"></div>
<button class="btn primary wide" onclick="saveMyPassword()">Save password</button>
<div class="muted" id="myPassMsg" style="margin-top:8px"></div>
</div>
</section>

<section class="page" id="vps"><div class="vps-tabs"><button class="vps-tab active" type="button" data-vtab="buy" onclick="vpsTab('buy')">Create New VPS</button><button class="vps-tab" type="button" data-vtab="panel" onclick="vpsTab('panel')">My VPS</button><button class="vps-tab admin-only" type="button" data-vtab="manage" onclick="vpsTab('manage')">Manage VPS</button></div><div id="vpsBuy"><div class="vps-head"><span class="vps-kicker">Isolated VPS account &middot; Provisioning</span><h2 style="margin:12px 0 6px">Create a VPS account</h2><p class="muted" style="margin:0">Each VPS gets its own username and password, separate from your wallet.</p><div class="vps-wallet">Wallet: <b id="vpsWallet">Rs 0</b></div></div><div class="panel"><div class="vps-step"><span class="vps-num">1</span><div><b>VPS credentials</b><div class="muted">Use this username and password to log in to your VPS panel.</div></div></div><div class="field"><label>VPS username</label><input id="vpsUser" placeholder="e.g. my_bot_panel" autocomplete="off" oninput="vpsRefreshUI()"><div class="muted">3-24 characters: lowercase letters, numbers, _ or -</div></div><div class="field"><label>VPS password</label><input id="vpsPass" type="password" placeholder="At least 6 characters" autocomplete="new-password"></div></div><div class="panel"><div class="vps-step"><span class="vps-num">2</span><div><b>Number of app slots</b><div class="muted">Each slot runs one independent 24/7 app or bot.</div></div></div><div class="vps-slots" id="vpsSlots"></div></div><div class="panel"><div class="vps-step"><span class="vps-num">3</span><div><b>RAM per app</b><div class="muted">Choose the memory for each app (30-day cycle).</div></div></div><div id="vpsRam"></div></div><div class="panel"><div class="vps-step"><span class="vps-num">4</span><div><b>Duration</b><div class="muted">Price is charged per month.</div></div></div><div class="field"><select id="vpsMonths" onchange="vpsRefreshUI()"><option value="1">1 month</option><option value="2">2 months</option><option value="3">3 months</option><option value="4">4 months</option><option value="5">5 months</option><option value="6">6 months</option><option value="7">7 months</option><option value="8">8 months</option><option value="9">9 months</option><option value="10">10 months</option><option value="11">11 months</option><option value="12">12 months</option></select></div></div><div class="panel vps-summary"><h3>Order summary</h3><div class="vps-row"><span>Action</span><b>New VPS account</b></div><div class="vps-row"><span>VPS username</span><b id="vpsSumUser">&ndash;</b></div><div class="vps-row"><span>App slots</span><b id="vpsSumSlots">1 slot(s)</b></div><div class="vps-row"><span>RAM per app</span><b id="vpsSumRam">&ndash;</b></div><div class="vps-row"><span>Duration</span><b id="vpsSumMonths">1 month</b></div><div class="vps-row"><span>Price per app / month</span><b id="vpsSumPer">&ndash;</b></div><div class="vps-total-big"><span>Total cost</span><b id="vpsTotal">Rs 0</b></div><div class="vps-row"><span>Your wallet</span><b id="vpsSumWallet">Rs 0</b></div><div class="vps-row"><span>Balance after</span><b id="vpsSumAfter">Rs 0</b></div><button class="btn primary wide" id="vpsSubmitBtn" type="button" onclick="vpsSubmit()" style="margin-top:12px">Create VPS</button><div class="muted vps-fine">Provisioned after admin approval. Isolated from your main wallet.</div></div></div><div id="vpsPanelTab" style="display:none"><div class="vps-grid" id="vpsMine"></div></div><div id="vpsManage" style="display:none"><div class="panel"><h2>App slot options</h2><div class="field"><label>Slot counts (comma separated)</label><input id="vpsSlotsIn" placeholder="1,2,3,5,10"></div></div><div class="panel"><h2>RAM tiers and prices</h2><div id="vpsAdminRam"></div><div class="vps-addrow"><input id="vpsNewLabel" placeholder="Label e.g. 2 GB"><input id="vpsNewVal" type="number" placeholder="Size"><select id="vpsNewUnit"><option>MB</option><option>GB</option></select><input id="vpsNewPrice" type="number" placeholder="Reseller Rs per app / month"><input id="vpsNewCPrice" type="number" placeholder="Customer Rs per app / month"></div><button class="btn" type="button" onclick="vpsAddTier()">Add RAM tier</button></div><div class="panel"><button class="btn primary wide" type="button" onclick="vpsSaveConfig()">Save slots, RAM and prices</button></div><div class="panel"><h2>VPS panel link</h2><div class="field"><input id="vpsPanelUrlIn" placeholder="https://..."></div><button class="btn primary wide" type="button" onclick="vpsSaveUrl()">Save link</button></div><div class="panel"><h2>Customer VPS orders</h2><div id="vpsAdminOrders"></div></div></div></section>
<section class="page" id="topup">
<div class="buyer-only">
<div class="wallet-hero">
<div class="wh-row"><span class="wh-label">Wallet balance</span><span class="wh-badge" id="walletCurBadge">LKR</span></div>
<div class="wh-amt" id="walletAmt">Rs 0</div>
<div class="wh-stats"><div><small>Pending</small><b id="walletPending">Rs 0</b></div><div><small>Approved</small><b id="walletApproved">Rs 0</b></div><div><small>Keys bought</small><b id="walletKeys">0</b></div></div>
</div>
<div class="panel" id="topupRequestPanel">
<h2>Add money to wallet</h2>
<div class="pay-info"><div class="pi-head"><span>How to pay</span><button class="mini" type="button" onclick="copyPayInfo()">Copy</button></div><div class="pi-body" id="paymentInstructions">Admin payment instructions will appear here.</div></div>
<div class="field"><label data-curlabel="Amount to add (%c)">Amount to add</label><input id="topupAmount" class="amt-input" type="number" inputmode="decimal" min="0" step="0.01" placeholder="0"><div class="chips" id="quickAmts"></div></div>
<div class="field"><label>Payment method</label><div class="chips" id="methodChips" style="margin-top:0"><button type="button" class="chip on" data-m="Bank transfer">Bank transfer</button><button type="button" class="chip" data-m="eZ Cash">eZ Cash</button><button type="button" class="chip" data-m="mCash">mCash</button><button type="button" class="chip" data-m="Other">Other</button></div><input type="hidden" id="topupMethod" value="Bank transfer"></div>
<div class="field"><label>Reference / sender name (optional)</label><input id="topupReference" maxlength="120" placeholder="Reference number or sender name"></div>
<div class="field"><label>Payment screenshot</label><label class="drop" id="dropZone"><input id="topupProof" type="file" accept="image/*"><img id="dropPreview" alt="Screenshot preview"><span class="drop-t"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg><b>Tap to upload screenshot</b><small>JPG or PNG, up to 5 MB</small></span><small id="dropName"></small></label></div>
<button class="btn primary wide" onclick="submitTopup()">Send top-up request</button>
<p class="muted center" style="margin:12px 0 0">Your wallet is credited after the admin checks your payment and approves it.</p>
</div>
<div class="panel"><h2>My top-up requests</h2><div id="myTopupRows"></div></div>
</div>
<div class="admin-only">
<div class="panel" id="topupAdminPanel">
<div class="sec-head"><h2>Top-up requests<span class="count-dot" id="topupPendingDot" style="display:none">0</span></h2><div class="range" id="topupFilter"><button type="button" class="chip on" data-f="pending">Pending</button><button type="button" class="chip" data-f="all">All</button></div></div>
<div class="muted" style="margin-bottom:6px">Check the screenshot before approving.</div>
<div id="topupAdminRows"></div>
</div>
</div>
</section>


<section class="page" id="support">
<div class="panel reseller-only">
<h2>Contact support</h2><div class="muted" id="supportContact"></div>
<div class="field"><label>Subject</label><input id="ticketSubject" maxlength="100" placeholder="What do you need help with?"></div>
<div class="field"><label>Category</label><select id="ticketCategory"><option>Payment / Wallet</option><option>Key generation</option><option>Product / Price</option><option>Login issue</option><option>Other</option></select></div>
<div class="field"><label>Message</label><textarea id="ticketMessage" maxlength="3000" placeholder="Describe the issue"></textarea></div>
<button class="btn primary" onclick="createTicket()">Send to admin</button>
</div>
<div class="panel"><h2 id="supportListTitle">Support messages</h2><div id="supportTicketRows"></div></div>
</section>

<section class="page" id="analytics">
<div class="sec-head" style="margin-bottom:12px"><h2 style="font-size:19px">Analytics</h2><div class="range" id="anRange"><button type="button" class="chip" data-days="1">Today</button><button type="button" class="chip" data-days="7">7 days</button><button type="button" class="chip on" data-days="30">30 days</button><button type="button" class="chip" data-days="90">90 days</button></div></div>
<div id="anBody"><div class="empty">Loading…</div></div>
</section>

<section class="page" id="discord">
<div class="panel">
<h2>Discord alerts</h2>
<p class="muted" style="margin:0 0 16px">Paste two Discord webhook links. The dashboard posts to them automatically, using Sri Lanka time. Keys are never sent.</p>
<div class="hook-row"><div class="field" style="margin-bottom:0"><label>1 · Payments &amp; orders link</label><input id="hookOrders" type="url" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></div>
<div class="hint">Key purchases (user, product, price), top-up requests, approvals, balance changes, support tickets, maintenance.</div>
<button class="btn" type="button" onclick="testDiscord('orders')">Send test</button></div>
<div class="hook-row"><div class="field" style="margin-bottom:0"><label>2 · Online activity link</label><input id="hookOnline" type="url" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></div>
<div class="hint">Who logs in, who comes back online, logouts and failed login attempts.</div>
<button class="btn" type="button" onclick="testDiscord('online')">Send test</button></div>
<div class="hook-row"><div class="field" style="margin-bottom:0"><label>3 · Backup link (dashboard storage)</label><input id="hookBackup" type="url" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></div></div>
<div class="field"><label>Send backup every (hours)</label><input id="backupHours" type="number" min="0.5" max="168" step="0.5" value="2"></div>
<button class="btn" type="button" onclick="backupNow()">Send backup now</button>
<button class="btn primary wide" type="button" onclick="saveBackupSchedule()">Save backup schedule</button>
<button class="btn primary wide" type="button" onclick="saveDiscord()">Save links</button>
<div class="muted" id="discordMsg" style="margin-top:10px"></div>
</div>
</section>

<section class="page" id="downloads">
<div class="panel admin-only">
<h2>Add download</h2>
<div class="field"><label>Product name</label><input id="downloadProduct" maxlength="80" placeholder="Product"></div>
<div class="field"><label>Download title</label><input id="downloadTitle" maxlength="120" placeholder="File or link name"></div>
<div class="field"><label>External link (optional)</label><input id="downloadUrl" type="url" placeholder="https://..."></div>
<div class="field"><label>Upload file (optional, max 8 MB)</label><input id="downloadFile" type="file"></div>
<div class="muted">Add an external link or upload a file. At least one is required.</div>
<button class="btn primary wide" onclick="addDownload()">Save download</button>
</div>
<div class="panel"><h2>Available downloads</h2><div id="downloadRows"></div></div>
</section>

<footer>SHADOWXCHEATZZ • RESELLER DASHBOARD</footer>
</div></div>
<div class="maint" id="maintScreen"><div class="big">🛠️</div><h1>Under Maintenance</h1><p>The site is being updated. Please wait. This screen will close by itself when maintenance is over.</p><button class="btn" onclick="logout()">Logout</button></div>
<div class="toast" id="toast"></div>

<script>
const $=id=>document.getElementById(id);
const SESSION_KEY='ffg_session';
let token='', S=null, current=null, txFilter='', purchased=[], expiryTimer=null;
let genProd='', genDur='', generating=false, purchasedInfo={product:'',duration:''};
const RATE=350;
let CUR=(()=>{try{return localStorage.getItem('ffg_cur')==='USD'?'USD':'LKR'}catch(e){return 'LKR'}})();
const rnd2=n=>Math.round(Number(n||0)*100)/100;
const toDisp=usd=>CUR==='LKR'?Number(usd||0)*RATE:Number(usd||0);
const fromDisp=v=>{const n=Number(v);if(!isFinite(n))return 0;return Math.round((CUR==='LKR'?n/RATE:n)*1e6)/1e6};
const dispNum=usd=>String(rnd2(toDisp(usd)));
function money(n){
  const v=rnd2(toDisp(n));
  if(CUR==='LKR')return 'Rs '+v.toLocaleString('en-US',{minimumFractionDigits:Number.isInteger(v)?0:2,maximumFractionDigits:2});
  return '$'+v.toFixed(2);
}
const fmtTime=t=>{try{return new Date(t).toLocaleString()}catch(e){return t}};
const UNIT_LABELS={Hour:'Hour(s)',Day:'Day(s)',Month:'Month(s)',Year:'Year(s)',Lifetime:'Lifetime'};
const TYPE_LABELS={purchase:'Key purchase',topup:'Balance added',deduct:'Balance removed'};
function safe(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function toast(s){const t=$('toast');t.textContent=s;t.classList.add('show');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('show'),2600)}
async function api(path,body,method){
  const opts={method:method||(body!==undefined?'POST':'GET'),headers:{'Content-Type':'application/json','X-Token':token}};
  if(body!==undefined)opts.body=JSON.stringify(body);
  let r;try{r=await fetch(path,opts)}catch(e){return {ok:false,status:0,data:{error:'Network error. Try again.'}}}
  let data={};try{data=await r.json()}catch(e){}
  return {ok:r.ok,status:r.status,data};
}
async function apiForm(path,form,method='POST'){
  let r;try{r=await fetch(path,{method,headers:{'X-Token':token},body:form})}catch(e){return {ok:false,status:0,data:{error:'Network error. Try again.'}}}
  let data={};try{data=await r.json()}catch(e){}
  return {ok:r.ok,status:r.status,data};
}
function copyTextValue(value){
  const done=()=>toast('Copied to clipboard.');
  if(navigator.clipboard&&window.isSecureContext)return navigator.clipboard.writeText(value).then(done).catch(()=>manualCopy(value));
  manualCopy(value);
}
function manualCopy(value){
  try{const a=document.createElement('textarea');a.value=value;a.style.position='fixed';a.style.opacity='0';document.body.appendChild(a);a.select();const ok=document.execCommand('copy');a.remove();toast(ok?'Copied to clipboard.':'Copy unavailable. Select and copy manually.')}
  catch(e){toast('Copy unavailable. Select and copy manually.')}
}

/* session: stays logged in for 2 hours */
function saveSession(t,role,name,seconds){
  localStorage.setItem(SESSION_KEY,JSON.stringify({token:t,role,name,expires:Date.now()+seconds*1000}));
}
function loadSession(){
  try{const s=JSON.parse(localStorage.getItem(SESSION_KEY)||'null');if(!s||Date.now()>s.expires){localStorage.removeItem(SESSION_KEY);return null}return s}catch(e){return null}
}
function clearSession(){localStorage.removeItem(SESSION_KEY);clearTimeout(expiryTimer)}
function armExpiry(expires){
  clearTimeout(expiryTimer);
  expiryTimer=setTimeout(()=>{toast('Your session ended. Please sign in again.');logout()},Math.max(0,expires-Date.now()));
}
function showLogin(){
  $('maintScreen').classList.remove('show');
  $('app').style.display='none';$('app').classList.remove('entering');
  const ls=$('loginScreen');ls.classList.remove('leaving');ls.style.display='grid';
}
function enterApp(animate){if(animate)welcomeSplash(current&&current.name);
  const ls=$('loginScreen');
  const show=()=>{
    ls.style.display='none';ls.classList.remove('leaving');
    const app=$('app');app.style.display='block';
    if(animate){app.classList.add('entering');setTimeout(()=>app.classList.remove('entering'),600)}
    document.querySelectorAll('.admin-only').forEach(x=>x.style.display=current.role==='admin'?'':'none');
    document.querySelectorAll('.reseller-only').forEach(x=>x.style.display=current.role==='reseller'?'':'none');
    if(S.sub)document.querySelectorAll('[data-page="subres"]').forEach(x=>x.style.display='none');
    document.querySelectorAll('.buyer-only').forEach(x=>x.style.display=(current.role==='reseller'||current.role==='customer')?'':'none');
    $('myKeysSettingsBtn').style.display='';
    showPage(current.role==='customer'?'gloryshop':'generator');
  };
  if(animate&&ls.style.display!=='none'){ls.classList.add('leaving');setTimeout(show,340)}else show();
}
async function logout(){
  if(token)await api('/api/logout',{});
  token='';current=null;S=null;purchased=[];txFilter='';
  clearSession();$('myKeysMenu').classList.remove('open');
  showLogin();
}
function toggleSettingsMenu(force){
  const menu=$('settingsMenu'),backdrop=$('settingsBackdrop');
  const open=typeof force==='boolean'?force:!menu.classList.contains('open');
  menu.classList.toggle('open',open);backdrop.classList.toggle('open',open);
  document.body.style.overflow=open?'hidden':'';
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')toggleSettingsMenu(false)});
function showPage(id){
  document.querySelectorAll('#nav button[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===id));
  document.querySelectorAll('#settingsMenu button[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===id));
  document.querySelectorAll('.page').forEach(p=>p.classList.toggle('active',p.id===id));
  toggleSettingsMenu(false);
  if(id==='transactions'&&!txFilter)renderTx();
  if(id==='topup')renderTopups();if(id==='vps')renderVps();
  if(id==='support')renderSupport();
  if(id==='profile')loadProfile();
  if(id==='mydash')loadMyDash();
  if(id==='downloads')renderDownloads();
  if(id==='analytics')loadAnalytics();
  if(id==='discord')renderDiscord();
  if(id==='ffglory')loadFFGlory();
  if(id==='subres')loadSubs();
  if(id==='accounts')loadAccounts();
  if(id==='likes')loadLikes();
  if(id==='likesadmin')loadLikesAdmin();
  if(id==='gloryshop'){loadGloryStore();loadGloryOrders();loadGloryActivity();}
}
document.querySelectorAll('#nav button[data-page],#settingsMenu button[data-page]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.page)));

$('loginForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const button=$('loginSubmit'),loader=$('loginLoading');
  button.disabled=true;button.textContent='SIGNING IN...';loader.classList.add('show');
  try{
    const r=await api('/api/login',{name:$('loginName').value.trim(),pass:$('loginPass').value});
    if(!r.ok){toast(r.data.error||'Incorrect username or password.');return;}
    token=r.data.token;current={role:r.data.role,name:r.data.name};
    saveSession(token,current.role,current.name,r.data.expiresIn||7200);
    armExpiry(Date.now()+(r.data.expiresIn||7200)*1000);
    $('loginPass').value='';
    if(await refresh(false))enterApp(true);
    else toast('Could not open the dashboard. Please try again.');
  }catch(err){console.error(err);toast('Could not sign in. Please try again.')}
  finally{if($('loginScreen').style.display!=='none'){button.disabled=false;button.textContent='SIGN IN →';loader.classList.remove('show')}}
});
$('loginPass').addEventListener('keydown',e=>{});

async function refresh(silent){
  const r=await api('/api/state');
  if(r.status===401){if(!silent)toast('Your session ended. Please sign in again.');if(!silent||!token)return false;clearSession();showLogin();return false}
  if(!r.ok){if(!silent)toast(r.data.error||'Could not load data.');return false}
  S=r.data;current={role:S.role,name:S.name};
  try{render()}catch(err){console.error('render',err)}
  return true;
}

/* product + price helpers */
function priceFor(prices,product,duration){
  const v=(prices||{})[product+'|'+duration];
  if(v!==undefined)return Number(v);
  const p=(S&&S.productPrices||[]).find(x=>x.product===product&&x.duration===duration);
  return p?Number(p.price):null;
}
const fmtPrice=v=>v===null||v===undefined?'Not set':money(v);
function subsFor(product,prices){
  const set=new Set((S.productSubs||{})[product]||[]);
  Object.keys(prices||{}).forEach(k=>{if(k.startsWith(product+'|'))set.add(k.slice(product.length+1))});
  return S.durations.filter(d=>set.has(d));
}
function fillDur(id,labels){
  const el=$(id),v=el.value;
  el.innerHTML=labels.length?labels.map(d=>'<option value="'+safe(d)+'">'+safe(d)+'</option>').join(''):'<option value="">No subscription</option>';
  if(labels.includes(v))el.value=v;
}
function refreshDurSelects(){
  fillDur('stockDuration',subsFor($('stockProduct').value,null));
  fillDur('priceDurationAdmin',subsFor($('priceProduct').value,null));
}
function fillSelects(){
  const prodOpts=S.products.map(p=>'<option value="'+safe(p)+'">'+safe(p)+'</option>').join('');
  ['stockProduct','priceProduct'].forEach(id=>{const el=$(id),v=el.value;el.innerHTML=prodOpts;if(S.products.includes(v))el.value=v});
  refreshDurSelects();
  syncCombos();
  const un=$('newDurUnit'),uv=un.value;
  un.innerHTML=(S.units||[]).map(u=>'<option value="'+u+'">'+UNIT_LABELS[u]+'</option>').join('');
  un.value=uv||'Day';
}
function updatePrice(){
  if(!S||generating)return;
  const btn=$('genBtn');
  const price=(genProd&&genDur)?priceFor(S.prices,genProd,genDur):null;
  const qty=Math.max(1,Math.min(20,Number($('quantity').value)||1));
  if(price===null){$('totalSmall').textContent='—';btn.disabled=true;return}
  btn.disabled=false;
  $('totalSmall').textContent=money(price*qty);
}
/* searchable boxes: tap, search, pick */
function makeCombo(boxId,listId,getOpts,onPick){
  const box=$(boxId),list=$(listId);let timer;
  const draw=f=>{
    const q=(f||'').trim().toLowerCase(),all=getOpts();
    const m=all.filter(o=>o.toLowerCase().includes(q));
    list.innerHTML=m.length?m.map(o=>'<div class="combo-item" data-v="'+safe(o)+'">'+safe(o)+'</div>').join(''):'<div class="combo-empty">'+(all.length?'No match':'Nothing available')+'</div>';
  };
  const open=()=>{if(box.disabled)return;draw('');list.classList.add('open')};
  const close=()=>list.classList.remove('open');
  box.addEventListener('focus',()=>{clearTimeout(timer);box.select();open()});
  box.addEventListener('click',()=>{if(!list.classList.contains('open'))open()});
  box.addEventListener('input',()=>{draw(box.value);list.classList.add('open')});
  let touching=false;list.addEventListener('touchstart',()=>{touching=true;clearTimeout(timer)},{passive:true});list.addEventListener('touchend',()=>{touching=false;timer=setTimeout(()=>{if(document.activeElement!==box){close();box.value=box._v||''}},350)},{passive:true});box.addEventListener('blur',()=>{timer=setTimeout(()=>{if(touching)return;close();box.value=box._v||''},200)});
  list.addEventListener('mousedown',e=>e.preventDefault());
  list.addEventListener('click',e=>{
    const it=e.target.closest('.combo-item');if(!it)return;
    box._v=it.dataset.v;box.value=it.dataset.v;close();box.blur();onPick(it.dataset.v);
  });
  return {set(v){if(document.activeElement===box)return;box._v=v||'';box.value=v||''}};
}
const prodCombo=makeCombo('productBox','productList',()=>S?S.products:[],v=>{genProd=v;genDur='';syncCombos();updatePrice()});
const durCombo=makeCombo('durationBox','durationList',()=>(S&&genProd)?subsFor(genProd,S.prices):[],v=>{genDur=v;updatePrice()});
function syncCombos(){
  if(!S)return;
  if(genProd&&!S.products.includes(genProd))genProd='';
  if(genDur&&!subsFor(genProd,S.prices).includes(genDur))genDur='';
  prodCombo.set(genProd);durCombo.set(genDur);
  $('durationBox').disabled=!genProd;
  $('durationBox').placeholder=genProd?'Select subscription':'Select product first';
}
$('quantity').addEventListener('input',updatePrice);
$('quantity').addEventListener('change',updatePrice);
$('stockProduct').addEventListener('change',refreshDurSelects);
$('priceProduct').addEventListener('change',refreshDurSelects);

async function assignKeys(){
  if(generating)return;
  if(!genProd||!genDur)return toast('Select product and subscription first.');
  const qty=Math.max(1,Math.min(20,Number($('quantity').value)||1));
  const product=genProd,duration=genDur,btn=$('genBtn');
  generating=true;btn.disabled=true;$('genMsg').style.display='none';
  for(let s=5;s>0;s--){btn.textContent='Generating... '+s+'s';await new Promise(r=>setTimeout(r,1000))}
  const r=await api('/api/assign',{product,duration,qty});
  generating=false;btn.textContent='Generate Keys';
  if(!r.ok){toast(r.data.required!==undefined?'Insufficient balance. Required: '+money(r.data.required):(r.data.error||'Could not generate keys.'));await refresh(false);updatePrice();return}
  purchased=r.data.keys;purchasedInfo={product,duration};
  $('genMsg').style.display='block';
  $('genMsg').textContent=purchased.length+' key(s) generated. Paid '+money(r.data.total)+'. Balance: '+money(r.data.balance)+'.';
  toast(purchased.length+' key(s) generated.');
  await refresh(false);
  renderPurchased();
}
function renderPurchased(){
  const panel=$('purchasedPanel');
  if(!purchased.length){panel.classList.add('hidden');return}
  panel.classList.remove('hidden');
  const product=purchasedInfo.product,duration=purchasedInfo.duration;
  $('purchasedList').innerHTML=purchased.map((k,i)=>'<div class="keyrow"><div><div class="pn">'+safe(product)+' · '+safe(duration)+'</div><div class="mono">'+safe(k)+'</div></div><button class="btn" data-pcopy="'+i+'">Copy</button></div>').join('');
}
$('purchasedList').addEventListener('click',e=>{const i=e.target.dataset.pcopy;if(i!==undefined)copyTextValue(purchased[+i])});
function copyPurchased(){if(!purchased.length)return toast('No keys yet.');copyTextValue(purchased.join('\n'))}

/* my keys */
function toggleMyKeysMenu(force){
  const menu=$('myKeysMenu');
  const open=typeof force==='boolean'?force:!menu.classList.contains('open');
  if(open)renderMyKeysDropdown();
  menu.classList.toggle('open',open);
}
function renderMyKeysDropdown(){
  const list=$('myKeysDropdownList'),keys=(S&&S.myKeys)||[];
  if(!keys.length){list.innerHTML='<div class="mykeys-empty">You have not bought any keys yet.</div>';return}
  list.innerHTML=keys.map((x,i)=>'<div class="keyrow"><div><div class="pn">'+safe(x.product)+' · '+safe(x.duration)+'</div><div class="mono">'+safe(x.key)+'</div></div><button class="btn" data-mcopy="'+i+'">Copy</button></div>').join('');
}
$('myKeysDropdownList').addEventListener('click',e=>{const i=e.target.dataset.mcopy;if(i!==undefined)copyTextValue(S.myKeys[+i].key)});
function copyAllMyKeys(){const keys=(S&&S.myKeys)||[];if(!keys.length)return toast('No keys yet.');copyTextValue(keys.map(x=>x.key).join('\n'))}

function renderKeysPage(){
  const isAdmin=S.role==='admin';
  const rows=isAdmin?S.allKeys:S.myKeys;
  $('keysTitle').textContent=isAdmin?'All sold keys':'My Keys';
  $('myKeys').innerHTML=rows.length
    ?rows.map((x,i)=>'<tr><td>'+safe(x.product)+'</td><td>'+safe(x.duration)+'</td><td class="mono">'+safe(x.key)+'</td><td>'+safe(x.owner||'-')+'</td><td>'+safe(x.date||'')+'</td><td><button class="btn" data-kcopy="'+i+'">Copy</button></td></tr>').join('')
    :'<tr><td colspan="6" class="empty">No keys yet.</td></tr>';
  $('myKeys').dataset.src=isAdmin?'all':'mine';
}
$('myKeys').addEventListener('click',e=>{const i=e.target.dataset.kcopy;if(i===undefined)return;const rows=$('myKeys').dataset.src==='all'?S.allKeys:S.myKeys;copyTextValue(rows[+i].key)});
function copyAllKeysPage(){const rows=$('myKeys').dataset.src==='all'?S.allKeys:S.myKeys;if(!rows.length)return toast('No keys yet.');copyTextValue(rows.map(x=>x.key).join('\n'))}

/* transactions (admin) */
function filterTx(name){txFilter=name||'';renderTx();if(name)showPage('transactions')}
function renderTx(){
  if(!S||S.role!=='admin')return;
  const all=S.transactions||[];
  const rows=txFilter?all.filter(t=>t.user===txFilter):all;
  $('txTitle').textContent=txFilter?'Transactions of '+txFilter:'All transactions';
  if(txFilter){
    const added=rows.filter(t=>t.kind==='topup').reduce((a,t)=>a+t.amount,0);
    const removed=rows.filter(t=>t.kind==='deduct').reduce((a,t)=>a-t.amount,0);
    const spent=rows.filter(t=>t.kind==='purchase').reduce((a,t)=>a-t.amount,0);
    const acc=(S.resellers||[]).find(x=>x.name===txFilter);
    const bal=acc?acc.balance:(txFilter===S.name?S.balance:0);
    $('txSummary').textContent='Current balance '+money(bal)+' · Added '+money(added)+' · Removed '+money(removed)+' · Spent '+money(spent);
  }else $('txSummary').textContent=all.length+' transaction(s)';
  $('txRows').innerHTML=rows.length?rows.map(t=>{
    const what=t.kind==='purchase'?safe(t.product)+(t.qty?' × '+t.qty:''):safe(t.note||'');
    const cls=t.amount<0?'neg':'pos';
    return '<tr><td>'+safe(fmtTime(t.time))+'</td><td><span class="link" data-txuser="'+safe(t.user)+'">'+safe(t.user)+'</span></td>'+
      '<td>'+safe(TYPE_LABELS[t.kind]||t.kind)+'</td><td>'+what+'</td><td>'+safe(t.duration||'')+'</td><td>'+(t.qty||'')+'</td>'+
      '<td class="'+cls+'">'+(t.amount<0?'−':'+')+money(Math.abs(t.amount))+'</td><td>'+safe(t.by)+'</td><td>'+money(t.balance)+'</td></tr>';
  }).join(''):'<tr><td colspan="9" class="empty">No transactions.</td></tr>';
}
$('txRows').addEventListener('click',e=>{const u=e.target.dataset.txuser;if(u)filterTx(u)});
function renderMyTx(){}

/* stock (admin) */
async function addStock(){
  const keys=$('stockInput').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  const r=await api('/api/stock',{product:$('stockProduct').value,duration:$('stockDuration').value,keys});
  if(!r.ok)return toast(r.data.error||'Could not add keys.');
  $('stockInput').value='';toast(r.data.added+' key(s) added.');await refresh(false);
}
function renderStock(){
  $('totalStock').textContent=S.inventoryTotal+S.assignedTotal;
  $('assignedStock').textContent=S.assignedTotal;
  $('availableStock').textContent=S.inventoryTotal;
  $('stockRows').innerHTML=S.inventory.length
    ?S.inventory.map(g=>'<tr><td>'+safe(g.product)+'</td><td>'+safe(g.duration)+'</td><td>'+g.count+'</td></tr>').join('')
    :'<tr><td colspan="3" class="empty">No stock yet.</td></tr>';
}

/* accounts + balances (admin) */
async function createReseller(){
  const name=$('newResellerName').value.trim();
  const r=await api('/api/resellers',{name,pass:$('newResellerPass').value,coins:fromDisp($('newResellerCoins').value)});
  if(!r.ok)return toast(r.data.error||'Could not create login.');
  $('newResellerName').value='';$('newResellerPass').value='';$('newResellerCoins').value='0';
  toast('Login created: '+name);await refresh(false);
}
async function changeCoins(mode){
  const r=await api('/api/coins',{reseller:$('coinReseller').value,amount:fromDisp($('coinAmount').value),mode,note:$('coinNote').value});
  if(!r.ok)return toast(r.data.error||'Could not update balance.');
  $('coinAmount').value='';$('coinNote').value='';toast('Balance updated.');await refresh(false);
}
function deleteResellerByIndex(i){const x=S.resellers[i];if(x)deleteReseller(x.name)}
async function deleteReseller(name){
  if(!confirm('Delete reseller '+name+'?'))return;
  const r=await api('/api/resellers/'+encodeURIComponent(name),undefined,'DELETE');
  if(!r.ok)return toast(r.data.error||'Could not delete.');
  toast('Reseller deleted.');await refresh(false);
}
$('resellerRows').addEventListener('click',e=>{
  const u=e.target.dataset.rname;if(u)return openReseller(u);
  const i=e.target.dataset.del;if(i!==undefined)deleteResellerByIndex(+i);
});
function renderAccounts(){
  $('resellerCount').textContent=S.resellers.length;
  $('resellerCoins').textContent=money(S.resellers.reduce((a,x)=>a+(Number(x.balance)||0),0));
  $('adminStockCount').textContent=S.inventoryTotal;
  $('resellerRows').innerHTML=S.resellers.length
    ?S.resellers.map((x,i)=>'<tr><td><span class="link" data-rname="'+safe(x.name)+'">'+safe(x.name)+'</span></td><td>'+money(x.balance)+'</td><td><button class="btn danger" data-del="'+i+'">Delete</button></td></tr>').join('')
    :'<tr><td colspan="3" class="empty">No reseller logins yet.</td></tr>';
  const accounts=[S.name].concat(S.resellers.map(x=>x.name));
  const opts=accounts.map(n=>'<option value="'+safe(n)+'">'+safe(n)+(n===S.name?' (admin)':'')+'</option>').join('');
  const old=$('coinReseller').value;$('coinReseller').innerHTML=opts;if(accounts.includes(old))$('coinReseller').value=old;
  const oldP=$('priceReseller').value;
  $('priceReseller').innerHTML=S.resellers.map(x=>'<option value="'+safe(x.name)+'">'+safe(x.name)+'</option>').join('');
  if(S.resellers.some(x=>x.name===oldP))$('priceReseller').value=oldP;
  renderPriceList();
  renderResellerDetail();
}
let selectedReseller='';
function openReseller(name){selectedReseller=name;renderResellerDetail();$('resellerDetail').scrollIntoView({behavior:'smooth',block:'start'})}
function closeReseller(){selectedReseller='';renderResellerDetail()}
let detailKeys=[];
function renderResellerDetail(){
  const box=$('resellerDetail');
  const r=(S.resellers||[]).find(x=>x.name===selectedReseller);
  if(!r){box.classList.add('hidden');box.innerHTML='';return}
  detailKeys=S.allKeys.filter(k=>k.owner===r.name);
  const txs=S.transactions.filter(t=>t.user===r.name);
  const custom=Object.keys(r.prices||{});
  box.classList.remove('hidden');
  box.innerHTML='<div class="mykeys-head"><h2 style="margin:0">Account: '+safe(r.name)+'</h2><button class="btn" data-rclose="1">Close</button></div>'+
    '<div class="stats" style="margin-top:12px">'+
    '<div class="stat"><small>Username</small><strong style="font-size:15px">'+safe(r.name)+'</strong></div>'+
    '<div class="stat"><small>Password</small><strong class="mono" style="font-size:15px">'+safe(r.password||'—')+'</strong></div>'+
    '<div class="stat"><small>Wallet</small><strong>'+money(r.balance)+'</strong></div>'+
    '<div class="stat"><small>Keys bought</small><strong>'+detailKeys.length+'</strong></div></div>'+
    '<h2>Keys bought</h2><div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Key</th><th>Date</th><th></th></tr></thead><tbody>'+
    (detailKeys.length?detailKeys.map((k,i)=>'<tr><td>'+safe(k.product)+'</td><td>'+safe(k.duration)+'</td><td class="mono">'+safe(k.key)+'</td><td>'+safe(k.date||'')+'</td><td><button class="btn" data-rkey="'+i+'">Copy</button></td></tr>').join(''):'<tr><td colspan="5" class="empty">No keys bought yet.</td></tr>')+
    '</tbody></table></div>'+
    '<h2 style="margin-top:14px">Transactions</h2><div class="tablewrap"><table><thead><tr><th>Time</th><th>Type</th><th>Product</th><th>Duration</th><th>Qty</th><th>Amount</th><th>By</th><th>Balance</th></tr></thead><tbody>'+
    (txs.length?txs.map(t=>'<tr><td>'+safe(fmtTime(t.time))+'</td><td>'+safe(TYPE_LABELS[t.kind]||t.kind)+'</td><td>'+safe(t.product||(t.note||''))+'</td><td>'+safe(t.duration||'')+'</td><td>'+(t.qty||'')+'</td><td class="'+(t.amount<0?'neg':'pos')+'">'+(t.amount<0?'−':'+')+money(Math.abs(t.amount))+'</td><td>'+safe(t.by)+'</td><td>'+money(t.balance)+'</td></tr>').join(''):'<tr><td colspan="8" class="empty">No transactions yet.</td></tr>')+
    '</tbody></table></div>'+
    '<h2 style="margin-top:14px">Custom prices</h2><div class="notice">'+(custom.length?custom.map(k=>{const [p,d]=k.split('|');return safe(p)+' · '+safe(d)+': '+money(r.prices[k])}).join('<br>'):'None. Product prices apply.')+'</div>';
}
$('resellerDetail').addEventListener('click',e=>{
  if(e.target.dataset.rclose){return closeReseller()}
  const i=e.target.dataset.rkey;if(i!==undefined)copyTextValue(detailKeys[+i].key);
});
function renderPriceList(){
  const r=(S.resellers||[]).find(x=>x.name===$('priceReseller').value),el=$('priceList');
  if(!r){el.textContent='Select a reseller to see their prices.';return}
  el.innerHTML='<b>'+safe(r.name)+'</b><br>'+S.products.map(p=>{
    const subs=subsFor(p,r.prices);
    return '<div style="margin-top:8px"><b>'+safe(p)+'</b><br>'+(subs.length?subs.map(d=>safe(d)+': '+fmtPrice(priceFor(r.prices,p,d))+(r.prices[p+'|'+d]!==undefined?' (custom)':'')).join(' · '):'No subscriptions')+'</div>';
  }).join('');
}
$('priceReseller').addEventListener('change',renderPriceList);
async function saveIndividualPrice(){
  const reseller=$('priceReseller').value;
  if($('priceAmount').value==='')return toast('Enter a price.');
  const amount=fromDisp($('priceAmount').value);
  const r=await api('/api/prices',{reseller,product:$('priceProduct').value,duration:$('priceDurationAdmin').value,amount});
  if(!r.ok)return toast(r.data.error||'Could not save price.');
  toast('Price saved for '+reseller);await refresh(false);
}
async function saveAccount(){
  const r=await api('/api/account',{currentPass:$('accCur').value,newName:$('accName').value.trim(),newPass:$('accNew').value});
  if(!r.ok)return $('accMsg').textContent=r.data.error||'Could not save.';
  current.name=r.data.name;$('accCur').value='';$('accNew').value='';
  $('accMsg').textContent='Saved.';toast('Account updated.');await refresh(false);
}

/* catalog (admin): products and their own subscriptions + prices */
function renderCatalog(){
  $('prodAdminRows').innerHTML=S.products.map(p=>'<tr><td><input value="'+safe(p)+'" data-pren="'+safe(p)+'"></td><td><button class="btn danger" data-pdel="'+safe(p)+'">Delete</button></td></tr>').join('')||'<tr><td colspan="2" class="empty">No products yet.</td></tr>';
  const el=$('ppProduct'),v=el.value;
  el.innerHTML=S.products.map(x=>'<option value="'+safe(x)+'">'+safe(x)+'</option>').join('');
  if(S.products.includes(v))el.value=v;
  renderProductSubs();
}
function renderProductSubs(){
  const p=$('ppProduct').value;
  const rows=(S.productPrices||[]).filter(x=>x.product===p).sort((a,b)=>S.durations.indexOf(a.duration)-S.durations.indexOf(b.duration));
  $('ppRows').innerHTML=rows.length
    ?rows.map(x=>'<tr><td>'+safe(x.duration)+'</td><td><input type="number" min="0" step="0.01" value="'+dispNum(x.price)+'" data-ppedit="'+safe(x.duration)+'" style="width:110px"></td><td><button class="btn danger" data-ppdel="'+safe(x.duration)+'">Delete</button></td></tr>').join('')
    :'<tr><td colspan="3" class="empty">No subscriptions for this product yet. Add one above.</td></tr>';
}
$('ppProduct').addEventListener('change',renderProductSubs);
async function addProductSub(){
  const product=$('ppProduct').value;
  if(!product)return toast('Add a product first.');
  if($('ppPrice').value==='')return toast('Enter a price.');
  const price=fromDisp($('ppPrice').value);
  const r=await api('/api/product-subs',{product,amount:$('newDurAmt').value,unit:$('newDurUnit').value,price});
  if(!r.ok)return toast(r.data.error||'Could not add subscription.');
  $('ppPrice').value='';toast('Subscription added to '+product+'.');await refresh(false);
}
$('ppRows').addEventListener('change',async e=>{
  const dur=e.target.dataset.ppedit;if(!dur)return;
  if(e.target.value===''){toast('Enter a price.');return refresh(false)}
  const r=await api('/api/product-prices',{product:$('ppProduct').value,duration:dur,price:fromDisp(e.target.value)});
  toast(r.ok?'Price saved.':(r.data.error||'Could not save price.'));await refresh(false);
});
$('ppRows').addEventListener('click',async e=>{
  const dur=e.target.dataset.ppdel;if(!dur)return;
  if(!confirm('Delete "'+dur+'" from this product?'))return;
  const r=await api('/api/product-prices',{product:$('ppProduct').value,duration:dur},'DELETE');
  toast(r.ok?'Subscription removed.':(r.data.error||'Could not remove.'));await refresh(false);
});
async function addProduct(){
  const r=await api('/api/products',{name:$('newProdName').value.trim()});
  if(!r.ok)return toast(r.data.error||'Could not add product.');
  $('newProdName').value='';toast('Product added.');await refresh(false);
}
$('prodAdminRows').addEventListener('change',async e=>{
  const old=e.target.dataset.pren;if(!old)return;
  const r=await api('/api/products/'+encodeURIComponent(old),{name:e.target.value.trim()},'PUT');
  if(!r.ok)toast(r.data.error||'Could not rename.');else toast('Product renamed.');
  await refresh(false);
});
$('prodAdminRows').addEventListener('click',async e=>{
  const name=e.target.dataset.pdel;if(!name)return;
  if(!confirm('Delete product "'+name+'"? Its keys in stock will be removed.'))return;
  const r=await api('/api/products/'+encodeURIComponent(name),undefined,'DELETE');
  if(!r.ok)return toast(r.data.error||'Could not delete.');
  toast('Product deleted.');await refresh(false);
});
/* maintenance */
function renderMaint(){
  const on=!!S.maintenance,isAdmin=S.role==='admin';
  $('maintScreen').classList.toggle('show',on&&!isAdmin);
  $('maintSwitch').classList.toggle('on',on);
  $('maintState').textContent=on?'ON':'OFF';
  if(on&&!isAdmin)toggleMyKeysMenu(false);
}
async function toggleMaintenance(){
  const r=await api('/api/maintenance',{on:!S.maintenance});
  if(!r.ok)return toast(r.data.error||'Could not change maintenance.');
  toast('Maintenance '+(r.data.maintenance?'ON':'OFF'));await refresh(false);
}
setInterval(async()=>{
  if(!token||!current||!S||document.hidden)return;
  try{
    if(current.role!=='admin'){
      const r=await fetch('/api/status');const d=await r.json();
      if(!!d.maintenance!==!!S.maintenance){await refresh(true);return}
    }
    const page=document.querySelector('.page.active');
    if(page&&(page.id==='support'||page.id==='topup'))await refresh(true);
  }catch(e){}
},10000);

/* render everything for current data */
function render(){
  if(!S||!current)return;
  renderMaint();
  fillSelects();
  const isAdmin=S.role==='admin';
  $('balance').textContent=money(S.balance);
  $('drawerBalance').textContent=money(S.balance);
  $('panelTitle').textContent=isAdmin?'Admin Panel':'Seller Panel';
  $('drawerName').textContent=S.name||'';
  $('drawerAvatar').textContent=(S.name||'?').replace(/^[^A-Za-z0-9]+/,'').charAt(0).toUpperCase()||'?';
  $('drawerRole').textContent=isAdmin?'ADMIN':(S.sub?'SUBRESELLER':(S.role==='customer'?'CUSTOMER':'RESELLER'));
  document.querySelectorAll('#settingsMenu [data-res]').forEach(el=>{el.textContent=isAdmin?el.dataset.adm:el.dataset.res});
  $('myKeysSettingsBtn').style.display='';
  document.querySelectorAll('.admin-only').forEach(x=>x.style.display=isAdmin?'':'none');
  $('priceAmount').placeholder='Price';
  renderKeysPage();
  renderMyKeysDropdown();
  updatePrice();
  renderPurchased();
  document.querySelectorAll('.reseller-only').forEach(x=>x.style.display=isAdmin?'none':'');
  if(S.sub)document.querySelectorAll('[data-page="subres"]').forEach(x=>x.style.display='none');
  if(isAdmin||S.role==='financial'){renderStock();renderAccounts();renderCatalog();renderTx();renderAdminPortal();renderDiscord()}
  renderTopups();renderSupport();renderDownloads();applyRoleUI();renderVps();notifyNew();
}

/* wallet top-ups: see the wallet section below */
$('topupAdminRows').addEventListener('click',async e=>{
  const id=e.target.dataset.proof;if(id){openTopupProof(id);return}
  const approve=e.target.dataset.approve;if(approve){if(!confirm('Approve this payment and credit the reseller wallet?'))return;const r=await api('/api/admin/topups/'+encodeURIComponent(approve)+'/approve',{});if(!r.ok)return toast(r.data.error||'Could not approve.');toast('Payment approved and wallet credited.');await refresh(false);return}
  const reject=e.target.dataset.reject;if(reject){const note=prompt('Reason for rejection (optional):')||'';const r=await api('/api/admin/topups/'+encodeURIComponent(reject)+'/reject',{note});if(!r.ok)return toast(r.data.error||'Could not reject.');toast('Request rejected.');await refresh(false)}
});
async function openTopupProof(id){
  let r;try{r=await fetch('/api/admin/topups/'+encodeURIComponent(id)+'/proof',{headers:{'X-Token':token}})}catch(e){return toast('Could not open proof.')}
  if(!r.ok)return toast('Could not open proof.');
  const blob=await r.blob(),url=URL.createObjectURL(blob),w=window.open('','_blank');
  if(!w){URL.revokeObjectURL(url);return toast('Allow pop-ups to view proof.')}
  w.document.write('<title>Payment proof</title><meta name="viewport" content="width=device-width,initial-scale=1"><body style="margin:0;background:#10091d;display:grid;place-items:center;min-height:100vh"><img style="max-width:96vw;max-height:96vh;object-fit:contain" src="'+url+'"></body>');
  w.addEventListener('beforeunload',()=>URL.revokeObjectURL(url));
}

/* admin account and portal settings */
async function createAdmin(){
  const name=$('newAdminName').value.trim(),pass=$('newAdminPass').value;
  const r=await api('/api/admins',{name,pass,role:$('newAdminRole').value});
  if(!r.ok){$('adminCreateMsg').textContent=r.data.error||'Could not create admin.';return}
  $('newAdminName').value='';$('newAdminPass').value='';$('adminCreateMsg').textContent='Admin login created.';toast('Admin login created.');await refresh(false);
}
async function savePortalSettings(){
  const r=await api('/api/admin/settings',{paymentInstructions:$('adminPaymentInstructions').value,supportEmail:$('adminSupportEmail').value.trim()});
  if(!r.ok){$('portalSettingsMsg').textContent=r.data.error||'Could not save settings.';return}
  $('portalSettingsMsg').textContent='Saved.';toast('Portal settings saved.');await refresh(false);
}
function renderAdminPortal(){
  if(!S||S.role!=='admin')return;
  $('roleUser').innerHTML=(S.roleUsers||[]).map(x=>'<option value="'+safe(x.name)+'">'+safe(x.name)+' ('+safe(x.role)+')</option>').join('')||'<option value="">No customer or reseller accounts</option>';
  $('adminPaymentInstructions').value=(S.settings&&S.settings.paymentInstructions)||'';
  $('adminSupportEmail').value=(S.settings&&S.settings.supportEmail)||'';
  const admins=S.admins||[];
  $('adminUsersRows').innerHTML=admins.length?admins.map(x=>'<div class="download-item"><div><b>'+safe(x.name)+'</b><div class="muted">'+(x.role==='financial'?'Financial admin':'Administrator')+'</div></div></div>').join(''):'<div class="empty">No admin accounts.</div>';
}

/* support tickets */
async function createTicket(){
  const subject=$('ticketSubject').value.trim(),message=$('ticketMessage').value.trim();
  if(!subject||!message)return toast('Enter a subject and message.');
  const r=await api('/api/support',{subject,category:$('ticketCategory').value,message});
  if(!r.ok)return toast(r.data.error||'Could not send message.');
  $('ticketSubject').value='';$('ticketMessage').value='';toast('Message sent to admin.');await refresh(false);
}
async function replyTicket(id){
  const input=$('reply-'+id),message=input?input.value.trim():'';if(!message)return toast('Type a reply first.');
  const r=await api('/api/support/'+encodeURIComponent(id)+'/reply',{message});
  if(!r.ok)return toast(r.data.error||'Could not send reply.');
  toast('Reply sent.');await refresh(false);
}
function renderSupport(){
  if(!S)return;
  const email=(S.settings&&S.settings.supportEmail)||'';
  $('supportContact').innerHTML=email?'Support email: <a href="mailto:'+safe(email)+'">'+safe(email)+'</a>':'Use the message form below to contact admin.';
  const tickets=S.supportTickets||[];
  $('supportListTitle').textContent=S.role==='admin'?'Support inbox':'My support requests';
  $('supportTicketRows').innerHTML=tickets.length?tickets.map(t=>'<div class="ticket"><div class="mykeys-head"><div><b>'+safe(t.subject)+'</b><div class="muted">'+safe(t.user)+' · '+safe(t.category)+' · '+safe(t.status.toUpperCase())+' · '+safe(t.updated)+'</div></div></div>'+(t.messages||[]).map(m=>'<div class="ticket-message"><small>'+safe(m.sender)+' · '+safe(m.created)+(m.role==='admin'?' · ADMIN':'')+'</small><div>'+safe(m.message).replace(/\n/g,'<br>')+'</div></div>').join('')+'<div class="field" style="margin-top:9px"><textarea id="reply-'+safe(t.id)+'" rows="2" placeholder="Write a reply"></textarea></div><button class="btn primary" data-ticket-reply="'+safe(t.id)+'">Send reply</button></div>').join(''):'<div class="empty">No support messages yet.</div>';
}
$('supportTicketRows').addEventListener('click',e=>{const id=e.target.dataset.ticketReply;if(id)replyTicket(id)});

/* downloads */
async function addDownload(){
  const title=$('downloadTitle').value.trim(),url=$('downloadUrl').value.trim(),file=$('downloadFile').files[0];
  if(!$('downloadProduct').value.trim())return toast('Enter the product name.');
  if(!title)return toast('Enter a download title.');
  if(!url&&!file)return toast('Add a link or choose a file.');
  if(file&&file.size>8*1024*1024)return toast('File must be 8 MB or smaller.');
  const fd=new FormData();fd.append('title',title);fd.append('product',$('downloadProduct').value.trim());fd.append('url',url);if(file)fd.append('file',file);
  const r=await apiForm('/api/admin/downloads',fd);
  if(!r.ok)return toast(r.data.error||'Could not save download.');
  $('downloadTitle').value='';$('downloadProduct').value='';$('downloadUrl').value='';$('downloadFile').value='';toast('Download saved.');await refresh(false);
}
function renderDownloads(){
  if(!S)return;
  const items=S.downloads||[],U=S.unlock||{level:0,total:0,step:10},isAdm=S.role==='admin';
  const top=isAdm
    ?'<div class="field"><label>Top-up amount needed per unlock</label><div class="mykeys-actions"><input id="topupStepInput" type="number" min="0.01" step="0.01" value="'+dispNum(U.step)+'"><button class="btn" type="button" onclick="saveTopupStep()">Save</button></div></div>'
    :'<div class="notice">Unlocked links: '+U.level+' · Approved top-ups: '+money(U.total)+' · Every '+money(U.step)+' of approved top-up unlocks one more link.</div>';
  $('downloadRows').innerHTML=top+(items.length?items.map(x=>{
    const needed=Math.max(0,(x.tier||0)*U.step-U.total);
    const locked=!isAdm&&x.locked;
    return '<div class="download-item"><div><b>'+safe(x.title)+'</b><div class="muted">'+safe(x.product||'General')+' · '+safe(x.created)+(x.file_name?' · '+safe(x.file_name):'')+(x.tier?' · unlock tier '+x.tier:'')+'</div>'
      +(locked?'<div class="muted">'+(needed>0?'Locked — top up '+money(needed)+' more to unlock':'Locked on your account')+'</div>':'')
      +'</div><div class="mykeys-actions">'
      +(!locked&&x.url?'<a class="btn" href="'+safe(x.url)+'" target="_blank" rel="noopener noreferrer">Open link</a>':'')
      +(!locked&&x.has_file?'<button class="btn primary" data-download="'+safe(x.id)+'">Download file</button>':'')
      +(isAdm?'<input type="number" min="0" step="1" value="'+(x.tier||0)+'" id="tier-'+safe(x.id)+'" style="width:70px"><button class="btn" type="button" data-download-tier="'+safe(x.id)+'">Set tier</button><button class="btn danger" data-download-delete="'+safe(x.id)+'">Delete</button>':'')
      +'</div></div>';
  }).join(''):'<div class="empty">No downloads yet.</div>');
}
$('downloadRows').addEventListener('click',e=>{const id=e.target.dataset.downloadTier;if(id)saveDownloadTier(id)});
async function saveDownloadTier(id){
  const r=await api('/api/admin/downloads/'+encodeURIComponent(id)+'/tier',{tier:Number($('tier-'+id).value||0)});
  toast(r.ok?'Tier saved.':(r.data.error||'Could not save tier.'));
  if(r.ok)await refresh(false);
}
async function saveTopupStep(){
  const r=await api('/api/admin/topup-step',{step:fromDisp($('topupStepInput').value)});
  toast(r.ok?'Top-up amount saved.':(r.data.error||'Could not save.'));
  if(r.ok)await refresh(false);
}
$('downloadRows').addEventListener('click',async e=>{
  const id=e.target.dataset.download;if(id){let r;try{r=await fetch('/api/downloads/'+encodeURIComponent(id)+'/file',{headers:{'X-Token':token}})}catch(err){return toast('Download failed.')};if(!r.ok)return toast('Download failed.');const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='download';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);return}
  const del=e.target.dataset.downloadDelete;if(del){if(!confirm('Delete this download?'))return;const r=await api('/api/admin/downloads/'+encodeURIComponent(del),undefined,'DELETE');if(!r.ok)return toast(r.data.error||'Could not delete.');toast('Download deleted.');await refresh(false)}
});

/* page-load: restore a session within the last 2 hours */
(async function start(){
  const s=loadSession();
  if(!s){showLogin();return}
  token=s.token;current={role:s.role,name:s.name};
  armExpiry(s.expires);
  if(await refresh(true)){enterApp(false)}else{clearSession();showLogin()}
})();

/* reseller account: change own password */
async function saveMyPassword(){
  const r=await api('/api/password',{currentPass:$('myCurPass').value,newPass:$('myNewPass').value});
  if(!r.ok)return $('myPassMsg').textContent=r.data.error||'Could not change password.';
  $('myCurPass').value='';$('myNewPass').value='';$('myPassMsg').textContent='Password changed.';toast('Password changed.');
}

/* backup + restore (admin) */
async function downloadBackup(){
  const r=await fetch('/api/admin/backup',{headers:{'X-Token':token}});
  if(!r.ok)return toast('Could not create backup.');
  const blob=await r.blob();
  const cd=r.headers.get('Content-Disposition')||'';
  const m=cd.match(/filename="([^"]+)"/);
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=m?m[1]:'ShadowX-backup.json';
  document.body.appendChild(a);a.click();a.remove();
  toast('Backup downloaded.');
}
async function restoreBackup(){
  const f=$('restoreFile').files[0];
  if(!f)return $('restoreMsg').textContent='Choose a backup file first.';
  let data;
  if(f.size>200*1024*1024)return $('restoreMsg').textContent='This backup is over 200 MB.';
  if(!confirm('Restore this backup? Accounts, prices, stock and transactions in the file will be added or updated.'))return;
  let resp;
  try{resp=await fetch('/api/admin/restore',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Token':token},body:f})}catch(e){return $('restoreMsg').textContent='Network error. Try again.'}
  let jd={};try{jd=await resp.json()}catch(e){}
  const r={ok:resp.ok,data:jd};
  if(!r.ok)return $('restoreMsg').textContent=r.data.error||'Restore failed.';
  const c=r.data.counts||{};
  $('restoreMsg').textContent='Restored: '+Object.keys(c).map(k=>k+' '+c[k]).join(', ')+'.';
  $('restoreFile').value='';toast('Backup restored. Refreshing…');await refresh(false);setTimeout(()=>location.reload(),1500);
}


/* ===== currency (LKR default, switch to USD any time; data stays stored in USD) ===== */
function setCurrency(c){CUR=c==='USD'?'USD':'LKR';try{localStorage.setItem('ffg_cur',CUR)}catch(e){}applyCur()}
function applyCur(){
  document.querySelectorAll('[data-curlabel]').forEach(el=>{el.textContent=el.dataset.curlabel.replace('%c',CUR==='LKR'?'Rs':'$')});
  document.querySelectorAll('.cur-seg button').forEach(b=>b.classList.toggle('on',b.dataset.cur===CUR));
  const hint=CUR==='LKR'?'Prices are entered in LKR (Rs).':'Prices are entered in USD ($). Rate: $1 = Rs '+RATE+'.';
  ['ppPricePreview','priceAmountPreview'].forEach(id=>{const e=$(id);if(e)e.textContent=hint});
  $('balance').textContent=money(S?S.balance:0);$('drawerBalance').textContent=money(S?S.balance:0);
  if(S){try{render()}catch(err){console.error('render',err)}}
}
document.querySelectorAll('.cur-seg button').forEach(b=>b.addEventListener('click',()=>setCurrency(b.dataset.cur)));

/* ===== wallet page ===== */
let tuFilter='pending';
function copyPayInfo(){const t=$('paymentInstructions').textContent.trim();if(!t)return toast('Nothing to copy.');copyTextValue(t)}
function resetDrop(){$('dropZone').classList.remove('has');$('dropPreview').removeAttribute('src');$('dropName').textContent='';$('topupProof').value=''}
$('topupProof').addEventListener('change',()=>{
  const f=$('topupProof').files[0];
  if(!f){resetDrop();return}
  $('dropName').textContent=f.name;
  if(f.type.startsWith('image/')){$('dropPreview').src=URL.createObjectURL(f);$('dropZone').classList.add('has')}
});
$('quickAmts').addEventListener('click',e=>{const q=e.target.dataset.q;if(q){$('topupAmount').value=q;$('topupAmount').focus()}});
$('methodChips').addEventListener('click',e=>{const m=e.target.dataset.m;if(!m)return;$('topupMethod').value=m;document.querySelectorAll('#methodChips .chip').forEach(c=>c.classList.toggle('on',c.dataset.m===m))});
$('topupFilter').addEventListener('click',e=>{const f=e.target.dataset.f;if(!f)return;tuFilter=f;document.querySelectorAll('#topupFilter .chip').forEach(c=>c.classList.toggle('on',c.dataset.f===f));renderTopups()});
async function submitTopup(){
  const file=$('topupProof').files[0];
  const shown=Number($('topupAmount').value||0);
  if(!(shown>0))return toast('Enter a valid amount.');
  if(!file)return toast('Attach the payment screenshot.');
  if(!file.type.startsWith('image/'))return toast('The proof must be an image.');
  if(file.size>5*1024*1024)return toast('Screenshot must be 5 MB or smaller.');
  const fd=new FormData();fd.append('amount',String(fromDisp(shown)));fd.append('method',$('topupMethod').value);
  fd.append('reference',$('topupReference').value);fd.append('proof',file);
  const r=await apiForm('/api/topups',fd);
  if(!r.ok)return toast(r.data.error||'Could not send request.');
  $('topupAmount').value='';$('topupReference').value='';resetDrop();
  toast('Top-up request sent to admin.');await refresh(false);
}
const badge=s=>'<span class="badge '+safe(s)+'">'+safe(s)+'</span>';
function renderTopups(){
  if(!S)return;
  $('paymentInstructions').textContent=(S.settings&&S.settings.paymentInstructions)||'Admin has not added payment instructions yet.';
  $('walletCurBadge').textContent=CUR;
  const qa=CUR==='LKR'?[500,1000,2000,5000]:[5,10,20,50];
  $('quickAmts').innerHTML=qa.map(v=>'<button type="button" class="chip" data-q="'+v+'">'+(CUR==='LKR'?'Rs ':'$')+v.toLocaleString('en-US')+'</button>').join('');
  const mine=(S.topups||[]).filter(x=>x.user===S.name);
  const sum=st=>mine.filter(x=>x.status===st).reduce((a,x)=>a+Number(x.amount||0),0);
  $('walletAmt').textContent=money(S.balance);
  $('walletPending').textContent=money(sum('pending'));
  $('walletApproved').textContent=money(sum('approved'));
  $('walletKeys').textContent=(S.myKeys||[]).length;
  $('myTopupRows').innerHTML=mine.length?mine.map(x=>'<div class="tcard st-'+safe(x.status)+'"><div class="tc-top"><div class="tc-main"><b>'+safe(money(x.amount))+'</b><span class="muted">'+safe(x.method)+' · '+safe(x.created)+'</span></div>'+badge(x.status)+'</div>'+
    (x.reference?'<div class="tc-meta">Ref: '+safe(x.reference)+'</div>':'')+(x.admin_note&&x.status!=='pending'?'<div class="tc-meta">'+safe(x.admin_note)+'</div>':'')+'</div>').join(''):'<div class="empty">No top-up requests yet.</div>';
  if(S.role==='admin'){
    const all=S.topups||[],pend=all.filter(x=>x.status==='pending');
    const dot=$('topupPendingDot');dot.textContent=pend.length;dot.style.display=pend.length?'inline-grid':'none';
    const list=tuFilter==='pending'?pend:all;
    $('topupAdminRows').innerHTML=list.length?list.map(x=>'<div class="tcard st-'+safe(x.status)+'"><div class="tc-top"><div class="tc-av">'+safe((x.user||'?').charAt(0).toUpperCase())+'</div><div class="tc-main"><b>'+safe(x.user)+'</b><span class="muted">'+safe(x.method)+' · '+safe(x.created)+'</span></div><div class="tc-amt">'+safe(money(x.amount))+'</div></div>'+
      '<div class="tc-meta">'+badge(x.status)+(x.reference?' &nbsp;Ref: '+safe(x.reference):'')+(x.admin_note?' &nbsp;· '+safe(x.admin_note):'')+'</div>'+
      '<div class="tc-actions"><button class="btn" data-proof="'+safe(x.id)+'">View proof</button>'+(x.status==='pending'?'<button class="btn primary" data-approve="'+safe(x.id)+'">Approve</button><button class="btn danger" data-reject="'+safe(x.id)+'">Reject</button>':'')+'</div></div>').join(''):'<div class="empty">'+(tuFilter==='pending'?'No pending requests.':'No top-up requests.')+'</div>';
  }
}

/* ===== analytics (admin) ===== */
let anDays=30,anMetric='revenue',anData=null;
const AN_ICON={purchase:'🛒',topup:'➕',deduct:'➖',login:'🟢',online:'🟢',logout:'⚪',failed_login:'🔴'};
function shortT(t){try{return new Date(String(t).replace(' ','T')).toLocaleString('en-GB',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})}catch(e){return t||''}}
async function loadAnalytics(days){
  if(days)anDays=days;
  document.querySelectorAll('#anRange .chip').forEach(b=>b.classList.toggle('on',+b.dataset.days===anDays));
  $('anBody').classList.add('loading');
  const r=await api('/api/admin/analytics?days='+anDays);
  $('anBody').classList.remove('loading');
  if(!r.ok)return toast(r.data.error||'Could not load analytics.');
  anData=r.data;renderAnalytics();
}
$('anRange').addEventListener('click',e=>{const d=e.target.dataset.days;if(d)loadAnalytics(+d)});
function barsSvg(vals,labels,chart){
  const W=340,base=128,top=14,H=150,n=vals.length,gap=n>45?1:(n>14?2:5);
  let bw=(W-gap*(n-1))/n;bw=Math.min(bw,n<=7?40:bw);
  const total=n*bw+gap*(n-1),x0=(W-total)/2,max=Math.max.apply(null,vals.concat([0.000001]));
  let g='<defs><linearGradient id="barg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b79cff"/><stop offset="1" stop-color="#6d28d9"/></linearGradient></defs>';
  [0.5,1].forEach(f=>{const y=base-f*(base-top);g+='<line x1="0" x2="'+W+'" y1="'+y+'" y2="'+y+'"/>'});
  vals.forEach((v,i)=>{const h=v>0?Math.max(3,v/max*(base-top)):1;g+='<rect class="bar" data-chart="'+chart+'" data-i="'+i+'" x="'+(x0+i*(bw+gap)).toFixed(2)+'" y="'+(base-h).toFixed(2)+'" width="'+bw.toFixed(2)+'" height="'+h.toFixed(2)+'" rx="'+Math.min(3,bw/2).toFixed(1)+'"/>'});
  labels.forEach(([i,t])=>{const x=x0+i*(bw+gap)+bw/2;g+='<text x="'+x.toFixed(1)+'" y="'+(H-4)+'" text-anchor="'+(i===0?'start':(i===n-1?'end':'middle'))+'">'+safe(t)+'</text>'});
  return '<svg class="chart" viewBox="0 0 '+W+' '+H+'">'+g+'</svg>';
}
function hbars(items,val,label,sub){
  const max=Math.max.apply(null,items.map(val).concat([0.000001]));
  return items.length?items.map(x=>'<div class="hbar"><div class="hbar-top"><span>'+safe(label(x))+'</span><span>'+sub(x)+'</span></div><div class="hbar-track"><div class="hbar-fill" style="width:'+Math.max(3,val(x)/max*100).toFixed(1)+'%"></div></div></div>').join(''):'<div class="empty">No data in this period.</div>';
}
function anMetricVal(s){return anMetric==='keys'?s.keys:(anMetric==='topups'?s.topups:s.revenue)}
function anFmt(v){return anMetric==='keys'?v+' key'+(v===1?'':'s'):money(v)}
function renderAnalytics(){
  const d=anData;if(!d)return;const t=d.totals,sr=d.series;
  const dl=x=>{const dt=new Date(x+'T00:00:00');return dt.toLocaleDateString('en-GB',{day:'numeric',month:'short'})};
  const n=sr.length,lab=n===1?[[0,dl(sr[0].date)]]:[[0,dl(sr[0].date)],[Math.floor((n-1)/2),dl(sr[Math.floor((n-1)/2)].date)],[n-1,dl(sr[n-1].date)]];
  const vals=sr.map(anMetricVal),sum=vals.reduce((a,b)=>a+b,0);
  const hrs=d.hours,hLab=[[0,'12am'],[6,'6am'],[12,'12pm'],[18,'6pm'],[23,'11pm']];
  const per=d.days===1?'today':'in the last '+d.days+' days';
  const feed=d.feed.map(f=>{
    const k=f.kind,amt=f.amount;
    let txt;if(k==='purchase')txt='bought '+safe(f.text);else if(k==='topup')txt='wallet +'+safe(money(Math.abs(amt)))+(f.text?' · '+safe(f.text):'');else if(k==='deduct')txt='wallet −'+safe(money(Math.abs(amt)))+(f.text?' · '+safe(f.text):'');
    else if(k==='login')txt='signed in';else if(k==='online')txt='came back online';else if(k==='logout')txt='signed out';else if(k==='failed_login')txt='failed login attempt';else txt=safe(f.text||k);
    const right=(k==='purchase'||k==='topup'||k==='deduct')?'<div class="feed-amt '+(amt<0?'neg':'pos')+'">'+(amt<0?'−':'+')+safe(money(Math.abs(amt)))+'</div>':'';
    return '<div class="feed-item"><div class="feed-ic">'+(AN_ICON[k]||'•')+'</div><div class="feed-main"><b>'+safe(f.user)+'</b> '+txt+'<small>'+safe(shortT(f.time))+'</small></div>'+right+'</div>';
  }).join('')||'<div class="empty">No activity yet.</div>';
  $('anBody').innerHTML=
   '<div class="an-grid">'+
   '<div class="an-card good"><small>Revenue</small><b>'+safe(money(t.revenue))+'</b><span>'+t.orders+' order'+(t.orders===1?'':'s')+'</span></div>'+
   '<div class="an-card"><small>Keys sold</small><b>'+t.keys+'</b><span>'+t.keysSoldAllTime+' all time</span></div>'+
   '<div class="an-card"><small>Wallet top-ups</small><b>'+safe(money(t.topupApproved+t.topupManual))+'</b><span>approved '+safe(money(t.topupApproved))+' · manual '+safe(money(t.topupManual))+'</span></div>'+
   '<div class="an-card"><small>Logins</small><b>'+t.logins+'</b><span>'+t.activeUsers+' different user'+(t.activeUsers===1?'':'s')+'</span></div>'+
   '<div class="an-card '+(t.pendingCount?'warn':'')+'"><small>Pending top-ups</small><b>'+t.pendingCount+'</b><span>'+safe(money(t.pendingAmount))+' waiting</span></div>'+
   '<div class="an-card"><small>Reseller wallets</small><b>'+safe(money(t.walletTotal))+'</b><span>'+t.resellers+' reseller'+(t.resellers===1?'':'s')+'</span></div>'+
   '<div class="an-card"><small>Keys in stock</small><b>'+t.stockLeft+'</b><span>'+d.lowStock.length+' running low</span></div>'+
   '<div class="an-card good"><small>Online now</small><b>'+d.online.length+'</b><span>seen in last 3 min</span></div>'+
   '</div>'+
   '<div class="panel"><div class="sec-head"><h2>Sales trend</h2><div class="range" id="anMetric"><button type="button" class="chip'+(anMetric==='revenue'?' on':'')+'" data-m="revenue">Revenue</button><button type="button" class="chip'+(anMetric==='keys'?' on':'')+'" data-m="keys">Keys</button><button type="button" class="chip'+(anMetric==='topups'?' on':'')+'" data-m="topups">Top-ups</button></div></div>'+
   '<div class="chart-cap" id="anCap">Total <b>'+safe(anFmt(anMetric==='keys'?sum:sum))+'</b> '+per+'. Tap a bar for the day.</div>'+barsSvg(vals,lab,'daily')+'</div>'+
   '<div class="panel"><h2>Top products</h2>'+hbars(d.products,x=>x.revenue,x=>x.name,x=>safe(money(x.revenue))+' · '+x.keys+' key'+(x.keys===1?'':'s'))+'</div>'+
   '<div class="panel"><h2>Top resellers</h2>'+hbars(d.resellers,x=>x.revenue,x=>x.name,x=>safe(money(x.revenue))+' · '+x.orders+' order'+(x.orders===1?'':'s'))+'</div>'+
   '<div class="panel"><h2>Busy hours (Sri Lanka time)</h2><div class="chart-cap" id="anCapH">Tap a bar to see orders in that hour.</div>'+barsSvg(hrs,hLab,'hours')+'</div>'+
   '<div class="panel"><h2>Top-up methods</h2>'+hbars(d.methods,x=>x.amount,x=>x.name,x=>safe(money(x.amount))+' · '+x.count+'×')+'</div>'+
   '<div class="panel"><h2>Online now</h2>'+(d.online.length?d.online.map(n=>'<span class="online-chip">'+safe(n)+'</span>').join(''):'<div class="empty">Nobody is online right now.</div>')+'</div>'+
   (d.lowStock.length?'<div class="panel"><h2>Low stock</h2>'+d.lowStock.map(x=>'<div class="hbar-top" style="margin:8px 0"><span>'+safe(x.product)+' · '+safe(x.duration)+'</span><span class="'+(x.count===0?'neg':'')+'">'+x.count+' left</span></div>').join('')+'</div>':'')+
   '<div class="panel"><h2>Recent activity</h2>'+feed+'</div>';
}
$('anBody').addEventListener('click',e=>{
  const m=e.target.dataset&&e.target.dataset.m;
  if(m&&e.target.closest('#anMetric')){anMetric=m;renderAnalytics();return}
  const bar=e.target.closest&&e.target.closest('.bar');if(!bar||!anData)return;
  const i=+bar.dataset.i;
  document.querySelectorAll('#anBody .bar').forEach(b=>b.classList.toggle('sel',b===bar));
  if(bar.dataset.chart==='daily'){
    const s=anData.series[i],dt=new Date(s.date+'T00:00:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'});
    $('anCap').innerHTML='<b>'+safe(dt)+'</b> · '+safe(money(s.revenue))+' · '+s.keys+' key'+(s.keys===1?'':'s')+' · '+s.orders+' order'+(s.orders===1?'':'s')+' · top-ups '+safe(money(s.topups));
  }else{
    const h=i%12===0?12:i%12;$('anCapH').innerHTML='<b>'+h+(i<12?' AM':' PM')+'</b> · '+anData.hours[i]+' order'+(anData.hours[i]===1?'':'s');
  }
});

/* ===== Discord alerts (admin) ===== */
function renderDiscord(){
  if(!S||S.role!=='admin'||!S.discord)return;
  loadBackupHours();
  [['hookOrders','orders'],['hookOnline','online'],['hookBackup','backup']].forEach(([id,k])=>{const el=$(id);if(document.activeElement!==el&&!el.dataset.dirty)el.value=S.discord[k]||''});
}
['hookOrders','hookOnline','hookBackup'].forEach(id=>$(id).addEventListener('input',()=>{$(id).dataset.dirty='1'}));
async function saveDiscord(quiet){
  const r=await api('/api/admin/discord',{orders:$('hookOrders').value.trim(),online:$('hookOnline').value.trim(),backup:$('hookBackup').value.trim()});
  if(!r.ok){$('discordMsg').textContent=r.data.error||'Could not save.';return false}
  ['hookOrders','hookOnline','hookBackup'].forEach(id=>delete $(id).dataset.dirty);
  if(!quiet){$('discordMsg').textContent='Saved.';toast('Discord links saved.')}
  await refresh(true);return true;
}
async function testDiscord(kind){
  if(!(await saveDiscord(true)))return;
  $('discordMsg').textContent='Sending test…';
  const r=await api('/api/admin/discord/test',{kind});
  const msg=r.ok?'Test sent. Check your Discord channel.':(r.data.message||r.data.error||'Test failed.');
  $('discordMsg').textContent=msg;toast(msg);
}

async function loadBackupHours(){
  if(window._bhLoaded)return; window._bhLoaded=1;
  const r=await fetch('/api/admin/backup-schedule',{headers:{'X-Token':token}});
  if(r.ok){const d=await r.json();$('backupHours').value=d.hours}
}
async function saveBackupSchedule(){
  const hours=parseFloat($('backupHours').value);
  const r=await fetch('/api/admin/backup-schedule',{method:'POST',headers:{'Content-Type':'application/json','X-Token':token},body:JSON.stringify({hours})});
  const d=await r.json();
  $('discordMsg').textContent=r.ok?'Backup schedule saved: every '+d.hours+' hours.':(d.error||'Could not save.');
}
async function backupNow(){
  if(!(await saveDiscord(true)))return;
  $('discordMsg').textContent='Sending backup…';
  const r=await fetch('/api/admin/backup-now',{method:'POST',headers:{'X-Token':token}});
  const d=await r.json();
  $('discordMsg').textContent=d.message||d.error||'Done.';
}

/* ===== heartbeat: keeps "online now" accurate ===== */
setInterval(()=>{if(token&&current&&!document.hidden)api('/api/ping',{})},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&token&&current)api('/api/ping',{})});

applyCur();


function saveFinPerms(){
  const body={};
  ["products","subs","keys","resellers","balance","prices"].forEach(k=>{body[k]=$("fp-"+k).checked});
  api("/api/admin/financial-perms",body).then(r=>{
    toast(r.ok?"Financial admin permissions saved.":(r.data.error||"Could not save."));
    if(r.ok){["products","subs","keys","resellers","balance","prices"].forEach(k=>{$("fp-"+k).dataset.dirty=""});refresh(false)}
  });
}
function applyRoleUI(){
  applyAccountUI();
  if(!S||!current)return;
  const role=S.role,isAdmin=role==="admin",isStaff=isAdmin||role==="financial",perms=S.perms||{};
  document.querySelectorAll(".admin-only").forEach(x=>{x.style.display=isAdmin?"":"none"});
  document.querySelectorAll(".staff-only").forEach(x=>{x.style.display=isStaff?"":"none"});
  document.querySelectorAll(".reseller-only").forEach(x=>{x.style.display=role==="reseller"?"":"none"});
  if(role==="customer")document.querySelectorAll('[data-page="vps"]').forEach(x=>x.style.display="none");
  if(S.sub)document.querySelectorAll('[data-page="subres"]').forEach(x=>x.style.display="none");
  if(role==="customer")document.querySelectorAll('[data-page="vps"]').forEach(x=>x.style.display="none");
  document.querySelectorAll("[data-perm]").forEach(x=>{x.style.display=(isAdmin||(role==="financial"&&perms[x.dataset.perm]))?"":"none"});
  if(isAdmin){["products","subs","keys","resellers","balance","prices"].forEach(k=>{const el=$("fp-"+k);if(el&&!el.dataset.dirty)el.checked=!!perms[k]})}
}

function welcomeSplash(name){
  const d=document.createElement("div");d.className="welcome-splash";
  d.innerHTML='<div class="ws-inner"><div class="ws-logo">SHADOWXCHEATZZ</div><div class="ws-name">Welcome back, '+safe(name||"")+'</div><div class="ws-bar"><span></span></div></div>';
  document.body.appendChild(d);
  setTimeout(()=>d.classList.add("out"),1300);
  setTimeout(()=>d.remove(),1800);
}

const VPS_TABS={buy:"vpsBuy",panel:"vpsPanelTab",manage:"vpsManage"};
const VPS_RATE=350;
let vpsSel={slots:1,ram:0};
let vpsDraft=null;
function vpsTab(t){
  Object.keys(VPS_TABS).forEach(k=>{$(VPS_TABS[k]).style.display=k===t?"":"none"});
  document.querySelectorAll(".vps-tab").forEach(b=>b.classList.toggle("active",b.dataset.vtab===t));
}
function vpsFmtLeft(sec){
  if(sec<=0)return "expired";
  const d=Math.floor(sec/86400),h=Math.floor(sec%86400/3600),m=Math.floor(sec%3600/60),s=Math.floor(sec%60);
  return (d?d+"d ":"")+String(h).padStart(2,"0")+"h "+String(m).padStart(2,"0")+"m "+String(s).padStart(2,"0")+"s";
}
setInterval(()=>{document.querySelectorAll("[data-exp]").forEach(el=>{el.textContent=vpsFmtLeft(Number(el.dataset.exp)-Date.now()/1000)})},1000);
function vpsCfg(){return (S&&S.vpsConfig)||{slots:[1,2,3,5,10],ram:[]}}
function vpsSetSlots(n){vpsSel.slots=n;vpsRefreshUI()}
function vpsSetRam(i){vpsSel.ram=i;vpsRefreshUI()}
function vpsRefreshUI(){
  if(!S||!$("vpsSlots"))return;
  const cfg=vpsCfg();
  if(!cfg.slots.includes(vpsSel.slots))vpsSel.slots=cfg.slots[0]||1;
  if(vpsSel.ram>=cfg.ram.length)vpsSel.ram=0;
  $("vpsSlots").innerHTML=cfg.slots.map(n=>'<button type="button" class="vps-slot'+(n===vpsSel.slots?' on':'')+'" onclick="vpsSetSlots('+n+')"><b>'+n+'</b><span>App slot'+(n>1?'s':'')+'</span></button>').join("");
  $("vpsRam").innerHTML=cfg.ram.map((t,i)=>'<button type="button" class="vps-ramopt'+(i===vpsSel.ram?' on':'')+'" onclick="vpsSetRam('+i+')"><span class="vps-tag">OPTION '+(i+1)+'</span><b>'+safe(t.label)+' Dedicated RAM</b><span class="vps-price">Rs '+Number(t.price).toLocaleString()+' <small>/ app</small></span></button>').join("")||'<div class="muted">No RAM tiers yet.</div>';
  const t=cfg.ram[vpsSel.ram];
  const months=Number($("vpsMonths").value||1);
  const user=$("vpsUser").value.trim();
  const per=t?Number(t.price):0;
  const total=t?vpsSel.slots*per*months:0;
  const walletRs=Math.round(Number(S.balance||0)*VPS_RATE);
  $("vpsSumUser").textContent=user||"–";
  $("vpsSumSlots").textContent=vpsSel.slots+" slot(s)";
  $("vpsSumRam").textContent=t?t.label:"–";
  $("vpsSumMonths").textContent=months+" month"+(months>1?"s":"");
  $("vpsSumPer").textContent=t?"Rs "+per.toLocaleString()+" / app":"–";
  $("vpsTotal").textContent="Rs "+Math.round(total).toLocaleString();
  $("vpsWallet").textContent="Rs "+walletRs.toLocaleString();
  $("vpsSumWallet").textContent="Rs "+walletRs.toLocaleString();
  $("vpsSumAfter").textContent="Rs "+Math.round(walletRs-total).toLocaleString();
  $("vpsSubmitBtn").textContent="Create VPS • Rs "+Math.round(total).toLocaleString();
}
function vpsSubmit(){
  const cfg=vpsCfg(), t=cfg.ram[vpsSel.ram];
  if(!t){toast("No RAM tiers available yet.");return}
  const body={username:$("vpsUser").value.trim(),password:$("vpsPass").value,slots:vpsSel.slots,ram_id:t.id,months:Number($("vpsMonths").value)};
  api("/api/vps/order",body).then(r=>{
    if(!r.ok){toast(r.data.error||"Could not create VPS.");return}
    $("vpsPass").value="";
    toast("Submitted. Waiting for admin approval.");
    vpsTab("panel");
    refresh(true);
  });
}
function vpsOrderCard(o){
  const active=o.status==="active";
  let pill;
  if(o.status==="pending")pill='<span class="vps-pill pend">PENDING</span>';
  else if(active)pill='<button class="vps-active" type="button" style="width:auto;padding:8px 16px">ACTIVE</button>';
  else if(o.status==="expired")pill='<span class="vps-pill off">EXPIRED</span>';
  else pill='<span class="vps-pill rej">'+safe(String(o.status).toUpperCase())+'</span>';
  let info="";
  if(active)info='<div class="muted" style="margin-top:10px"><span data-exp="'+o.expires+'">'+vpsFmtLeft(o.expires-Date.now()/1000)+'</span> left &middot; Expires '+new Date(o.expires*1000).toLocaleDateString()+'</div>';
  else if(o.status==="pending")info='<div class="muted" style="margin-top:10px">Waiting for admin approval</div>';
  let btn="";
  if(active)btn=S.vpsPanelUrl?'<a class="btn primary wide" href="'+safe(S.vpsPanelUrl)+'" target="_blank" rel="noopener" style="display:block;text-align:center;margin-top:12px">Open VPS panel</a>':'<div class="muted" style="margin-top:12px">VPS panel link will be added soon.</div>';
  return '<div class="vps-card"><div class="vps-top"><div><b class="vps-user">'+safe(o.vps_user)+'</b><div class="muted" style="font-size:13px">'+safe(o.plan_name)+' &middot; '+o.months+' month(s)</div></div>'+pill+'</div>'+info+btn+'</div>';
}
function renderVps(){
  if(!S||!$("vpsMine"))return;
  vpsRefreshUI();
  const orders=S.vpsOrders||[];
  $("vpsMine").innerHTML=orders.length?orders.map(vpsOrderCard).join(""):'<div class="muted">No VPS accounts yet. Create one from the Create New VPS tab.</div>';
  if(S.role==="admin")renderVpsManage();
}
function renderVpsManage(){
  if(!vpsDraft)vpsDraft=JSON.parse(JSON.stringify(vpsCfg()));
  if(document.activeElement!==$("vpsSlotsIn"))$("vpsSlotsIn").value=vpsDraft.slots.join(",");
  $("vpsAdminRam").innerHTML=vpsDraft.ram.map((t,i)=>
    '<div class="vps-row"><span>'+safe(t.label)+' &middot; Reseller Rs '+Number(t.price).toLocaleString()+' &middot; Customer Rs '+Number(t.customer_price!==undefined?t.customer_price:t.price).toLocaleString()+' / app / month</span><button class="btn" type="button" onclick="vpsDelTier('+i+')">Remove</button></div>'
  ).join("")||'<div class="muted">No tiers yet.</div>';
  $("vpsAdminOrders").innerHTML=(S.vpsOrders||[]).map((o,i)=>
    '<div class="vps-row"><span>'+safe(o.user)+' &middot; '+safe(o.vps_user)+' &middot; '+safe(o.plan_name)+' &middot; '+o.months+' mo &middot; <b>'+safe(o.status)+'</b></span>'
    +(o.status==="pending"?'<span><button class="btn primary" type="button" onclick="vpsApprove('+i+')">Approve</button> <button class="btn" type="button" onclick="vpsReject('+i+')">Reject</button></span>':'')+'</div>'
  ).join("")||'<div class="muted">No orders yet.</div>';
  if(document.activeElement!==$("vpsPanelUrlIn"))$("vpsPanelUrlIn").value=S.vpsPanelUrl||"";
}
function vpsAddTier(){
  const label=$("vpsNewLabel").value.trim(),v=Number($("vpsNewVal").value),unit=$("vpsNewUnit").value,price=Number($("vpsNewPrice").value);
  if(!label||!(v>0)||!(price>=0)){toast("Enter a label, size and price.");return}
  const mb=unit==="GB"?Math.round(v*1024):Math.round(v);
  vpsDraft.ram.push({id:"",label:label,mb:mb,price:price,customer_price:(document.getElementById("vpsNewCPrice").value!==""?Number(document.getElementById("vpsNewCPrice").value):price)});
  ["vpsNewLabel","vpsNewVal","vpsNewPrice","vpsNewCPrice"].forEach(id=>{$(id).value=""});
  renderVpsManage();
}
function vpsDelTier(i){vpsDraft.ram.splice(i,1);renderVpsManage()}
function vpsSaveConfig(){
  const typed=$("vpsSlotsIn").value.split(",").map(x=>parseInt(x.trim(),10)).filter(x=>x>0);
  const body={slots:typed.length?typed:vpsDraft.slots,ram:vpsDraft.ram};
  api("/api/vps/config",body).then(r=>{
    toast(r.ok?"Slots, RAM and prices saved.":(r.data.error||"Could not save."));
    if(r.ok)vpsDraft=null;
    refresh(true);
  });
}
function vpsApprove(i){
  const o=S.vpsOrders[i];
  api("/api/vps/orders/"+o.id+"/approve",{}).then(r=>{toast(r.ok?"Approved. Timer started.":(r.data.error||"Could not approve.")); refresh(true)});
}
function vpsReject(i){
  const o=S.vpsOrders[i];
  if(!confirm("Reject this order and refund the customer?"))return;
  api("/api/vps/orders/"+o.id+"/reject",{}).then(r=>{toast(r.ok?"Order rejected and refunded.":(r.data.error||"Could not reject.")); refresh(true)});
}
function vpsSaveUrl(){
  api("/api/vps/settings",{panel_url:$("vpsPanelUrlIn").value.trim()}).then(r=>{toast(r.ok?"Panel link saved.":(r.data.error||"Could not save.")); refresh(true)});
}
function notifyNew(){
  if(!S||!S.notifications||!S.notifications.length)return;
  const list=S.notifications;S.notifications=[];
  list.forEach(n=>toast(n.message));
  api("/api/notifications/read",{});
}

const THEME_VARS=[["--bg","Background"],["--panel","Panels"],["--line","Borders"],["--txt","Text"],["--mut","Muted text"],["--acc","Accent"],["--acc2","Accent dark"],["--red","Danger"],["--ok","Success"]];
const THEME_DEF={"--bg":"#0a0614","--panel":"#120b22","--line":"#2a1c4a","--txt":"#ece8ff","--mut":"#8f84b4","--acc":"#8b5cf6","--acc2":"#6d28d9","--red":"#ff3b5c","--ok":"#22c55e"};
function applyColors(colors){
  const r=document.documentElement.style;
  THEME_VARS.forEach(([v])=>r.removeProperty(v));
  Object.keys(colors||{}).forEach(k=>r.setProperty(k,colors[k]));
}
function renderThemeRows(colors){
  const box=$("themeRows"); if(!box)return;
  box.innerHTML=THEME_VARS.map(([v,label])=>'<label style="display:flex;align-items:center;justify-content:space-between;margin:8px 0">'+label+'<input type="color" id="tc'+v+'" value="'+((colors&&colors[v])||THEME_DEF[v])+'" oninput="previewServerTheme()" style="width:56px;height:36px;border:0;background:none;padding:0"></label>').join("");
}
function themeFromRows(){const c={};THEME_VARS.forEach(([v])=>{c[v]=$("tc"+v).value});return c}
function previewServerTheme(){applyColors(themeFromRows())}
function saveServerTheme(){
  const colors=themeFromRows();
  api("/api/theme",{colors:colors}).then(r=>{
    toast(r.ok?"Colours saved for all users.":(r.data.error||"Could not save."));
    if(r.ok)applyColors(colors);
  });
}
function resetServerTheme(){
  api("/api/theme",{colors:{}}).then(r=>{
    toast(r.ok?"Colours reset to default.":(r.data.error||"Could not reset."));
    if(r.ok){applyColors({});renderThemeRows({})}
  });
}
function loadServerTheme(){
  fetch("/api/theme").then(r=>r.json()).then(d=>{applyColors(d.colors||{});renderThemeRows(d.colors||{})}).catch(()=>{});
}
loadServerTheme();

/* FFGlory reseller storefront */
let gloryStoreData=[],gloryAdminDraft=[];
function gloryMoney(v){return 'Rs '+Number(v||0).toLocaleString(undefined,{maximumFractionDigits:2})}
function renderGloryNotices(all){
  let box=$('gloryNoticeBox');
  if(!box){box=document.createElement('div');box.id='gloryNoticeBox';const cards=$('gloryStoreCards');if(cards)cards.parentNode.insertBefore(box,cards)}
  box.innerHTML=all.filter(x=>x.notice).map(x=>'<div class="notice"><b>'+ffgEsc(x.region_name)+':</b> '+ffgEsc(x.notice)+'</div>').join('');
  const sel=$('gloryNoticeRegion');
  if(sel)sel.innerHTML=all.map(x=>'<option value="'+ffgEsc(x.id)+'">'+ffgEsc(x.region_name)+'</option>').join('');
}
async function saveGloryNotice(){
  const r=await api('/api/ffglory/store/notice',{region_id:$('gloryNoticeRegion').value,message:$('gloryNoticeText').value.trim()});
  $('gloryNoticeMsg').textContent=r.ok?'Notice saved.':(r.data.error||'Could not save notice.');
  if(r.ok)loadGloryStore();
}
async function loadGloryStore(){const status=$('gloryStoreStatus');if(status)status.textContent='Refreshing regions…';const r=await api('/api/ffglory/store');if(!r.ok){if(status)status.textContent=r.data.error||'Store unavailable.';return}renderGloryNotices(r.data.regions||[]);gloryStoreData=(r.data.regions||[]).filter(x=>x.enabled!==false);$('gloryWallet').textContent=money(S&&S.balance);$('gloryRegionCount').textContent=gloryStoreData.length;const sel=$('gloryBuyRegion'),old=sel.value;sel.innerHTML=gloryStoreData.map(x=>'<option value="'+ffgEsc(x.id)+'">'+ffgEsc(x.region_name)+' · '+ffgEsc(x.tier)+' · '+gloryMoney(x.price_rs)+'</option>').join('')||'<option value="">No regions enabled</option>';if(gloryStoreData.some(x=>x.id===old))sel.value=old;$('gloryStoreCards').innerHTML=gloryStoreData.map(x=>'<div class="download-item"><b>'+ffgEsc(x.region_name)+' · '+ffgEsc(x.tier)+'</b><strong>'+gloryMoney(x.price_rs)+'</strong></div>').join('')||'<div class="empty">No regions enabled.</div>';$('gloryStoreStatus').textContent='Store refreshed. Auto-refresh every 60 seconds.';updateGloryBuyPrice()}
function updateGloryBuyPrice(){const x=gloryStoreData.find(v=>v.id===$('gloryBuyRegion').value);$('gloryBuyPrice').textContent=x?'Price: '+gloryMoney(x.price_rs)+' · '+x.tier+' credit':'Choose a region.'}
$('gloryBuyRegion')?.addEventListener('change',updateGloryBuyPrice);
async function buyGloryGroup(){const region=$('gloryBuyRegion').value,clan_id=$('gloryBuyClan').value.trim();if(!region||!clan_id)return toast('Choose a region and enter clan ID.');if(!/^[A-Za-z0-9_-]{1,40}$/.test(clan_id))return toast('Invalid clan ID.');const x=gloryStoreData.find(v=>v.id===region);if(!x)return toast('Refresh regions first.');if(!confirm('Launch '+x.region_name+' for '+gloryMoney(x.price_rs)+'?'))return;const b=document.querySelector('#gloryshop button[onclick="buyGloryGroup()"]');if(b)b.disabled=true;$('gloryBuyMsg').textContent='Checking upstream credits…';try{const r=await api('/api/ffglory/store/buy',{region,clan_id,request_id:(crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random())});$('gloryBuyMsg').textContent=r.ok?'Launched! Group ID: '+r.data.group_id+' · Charged '+gloryMoney(r.data.charged):(r.data.error||'Purchase failed.');if(r.ok){$('gloryBuyClan').value='';await refresh(true);await loadGloryStore();await loadGloryOrders()}}finally{if(b)b.disabled=false}}
function ffgStatusMarkup(status){const v=String(status||'unknown').toLowerCase();const on=['active','running','online','enabled','started'].includes(v);return '<span class="ffg-status"><i class="ffg-dot '+(on?'online':'offline')+'"></i>'+(on?'ONLINE':'OFFLINE')+'</span> <span class="muted">('+ffgEsc(status||'Not reported')+')</span>'}
function invDash(v){return (v===null||v===undefined||v==='')?'—':ffgEsc(String(v))}
function invoicePage(o){
  const cards=(o.highlights||[]).map(h=>'<div class="hl '+h.cls+'"><div class="hl-l">'+ffgEsc(h.label)+'</div><div class="hl-v">'+invDash(h.value)+'</div></div>').join('<div class="arrow">&rarr;</div>');
  const meta=(o.meta||[]).map(([k,v])=>'<div><small>'+ffgEsc(k)+'</small><b>'+invDash(v)+'</b></div>').join('');
  const rows=(o.rows||[]).map(([k,v])=>'<tr><td>'+ffgEsc(k)+'</td><td>'+invDash(v)+'</td></tr>').join('');
  return '<!doctype html><html><head><meta charset="utf-8"><title>'+ffgEsc(o.title)+' '+ffgEsc(o.number)+'</title><style>'
    +'body{font-family:Segoe UI,Arial,sans-serif;background:#f4f1fb;margin:0;padding:28px;color:#1f1733}'
    +'.card{max-width:820px;margin:0 auto;background:#fff;border-radius:18px;overflow:hidden;box-shadow:0 10px 40px rgba(60,20,120,.18)}'
    +'.band{background:linear-gradient(90deg,#7c3aed,#a855f7);color:#fff;padding:26px 30px;display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}'
    +'.band h1{margin:0;font-size:26px;letter-spacing:.5px}.band .sub{color:#ede9fe;font-size:13px;margin-top:4px}'
    +'.idbox{background:#fff;color:#4c1d95;border-radius:14px;padding:14px 18px;text-align:right;min-width:220px}'
    +'.idbox small{display:block;color:#7c3aed;font-weight:800;letter-spacing:1.2px;font-size:11px}'
    +'.idbox code{display:block;font-family:Consolas,Menlo,monospace;font-size:21px;font-weight:800;letter-spacing:1px;margin-top:4px;user-select:all;word-break:break-all}'
    +'.body{padding:26px 30px}.meta{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:20px}'
    +'.meta div{background:#f5f3ff;border-radius:12px;padding:10px 14px;min-width:150px;flex:1}'
    +'.meta small{display:block;color:#6b5b95;font-size:11px;text-transform:uppercase;letter-spacing:.8px}.meta b{font-size:15px;word-break:break-word}'
    +'.hls{display:flex;align-items:center;gap:12px;margin:6px 0 24px}'
    +'.hl{flex:1;border-radius:16px;padding:20px;text-align:center}'
    +'.hl-l{font-size:12px;font-weight:800;letter-spacing:1px;text-transform:uppercase}'
    +'.hl-v{font-size:38px;font-weight:900;margin-top:4px}'
    +'.hl.before{background:#eef2ff;color:#3730a3}'
    +'.hl.after{background:linear-gradient(135deg,#dcfce7,#bbf7d0);color:#166534}'
    +'.arrow{font-size:30px;color:#7c3aed;font-weight:900}'
    +'table{width:100%;border-collapse:collapse}td{padding:12px 6px;border-bottom:1px solid #ece8f7;font-size:14px}'
    +'td:first-child{color:#6b5b95;width:38%}td:last-child{font-weight:700;word-break:break-word}'
    +'.foot{background:#faf8ff;padding:16px 30px;color:#6b5b95;font-size:12px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}'
    +'.btnrow{text-align:center;padding:18px}.btnrow button{background:#7c3aed;color:#fff;border:0;border-radius:10px;padding:11px 20px;font-weight:700;cursor:pointer}'
    +'@media print{body{background:#fff;padding:0}.card{box-shadow:none}.btnrow{display:none}}'
    +'</style></head><body><div class="card">'
    +'<div class="band"><div><h1>'+ffgEsc(o.title)+'</h1><div class="sub">Date: '+invDash(o.date)+'</div></div>'
    +'<div class="idbox"><small>'+ffgEsc(o.idLabel)+'</small><code>'+invDash(o.number)+'</code></div></div>'
    +'<div class="body"><div class="meta">'+meta+'</div>'
    +(cards?'<div class="hls">'+cards+'</div>':'')
    +'<table>'+rows+'</table></div>'
    +'<div class="foot"><span>'+ffgEsc(o.footer||'Thank you for your business.')+'</span><span>'+ffgEsc(o.website||'')+'</span></div>'
    +'<div class="btnrow"><button onclick="window.print()">Print / Save as PDF</button></div>'
    +'</div></body></html>';
}
function openInvoiceWindow(win,html){if(win){win.document.open();win.document.write(html);win.document.close()}}
async function loadGloryOrders(){const box=$('gloryMyOrders');if(!box)return;const r=await api('/api/ffglory/store/orders');if(!r.ok){box.textContent=r.data.error||'Could not load orders.';return}const rows=r.data.orders||[];box.innerHTML=rows.length?rows.map(o=>{const g=encodeURIComponent(o.group_id);return '<div class="download-item"><div style="flex:1;min-width:180px"><b>'+ffgEsc(o.region_name)+' · '+ffgEsc(o.clan_id)+'</b><div class="muted">Group: '+ffgEsc(o.group_id)+' · '+ffgEsc(o.created)+'</div><div>'+ffgStatusMarkup(o.status)+'</div><div class="muted" data-guild="'+ffgEsc(o.group_id)+'">Loading guild details…</div></div><button class="btn" onclick="gloryOwnAction(decodeURIComponent(\''+g+'\'),\'get-glory\')">Glory</button><button class="btn" onclick="gloryOwnAction(decodeURIComponent(\''+g+'\'),\'restart\')">Reset / Restart</button><button class="btn" onclick="gloryOwnAction(decodeURIComponent(\''+g+'\'),\'stop\')">Stop</button><button class="btn primary" onclick="openGloryInvoice(decodeURIComponent(\''+g+'\'))">Invoice</button></div>'}).join(''):'<div class="empty">No groups yet.</div>';
  rows.forEach(o=>fillGuildLine(o.group_id));}
async function fillGuildLine(gid){
  const r=await api('/api/ffglory/invoice/'+encodeURIComponent(gid));
  const el=[...document.querySelectorAll('[data-guild]')].find(x=>x.dataset.guild===gid);
  if(!el)return;
  if(!r.ok){el.textContent='Guild details unavailable right now.';return}
  const v=r.data.invoice,parts=[];
  if(v.guild_name)parts.push('Guild: '+v.guild_name);
  if(v.guild_level!=null&&v.guild_level!=='')parts.push('Level '+v.guild_level);
  if(v.server)parts.push('Server '+v.server);
  parts.push('Bots: '+v.bots);
  el.textContent=parts.join(' · ');
}
async function openGloryInvoice(gid){
  const win=window.open('','_blank');
  const r=await api('/api/ffglory/invoice/'+encodeURIComponent(gid));
  if(!r.ok){if(win)win.close();return toast(r.data.error||'Could not create invoice.')}
  const v=r.data.invoice;
  openInvoiceWindow(win,invoicePage({
    title:'Invoice',idLabel:'INVOICE NO',number:v.invoice_no,date:v.date,website:v.website,
    footer:'Thank you for your business. Keep this invoice for your records.',
    meta:[['Billed to',v.seller],['Role',v.seller_role],['Server',v.server],['Guild ID',v.guild_id]],
    rows:[['Guild name',v.guild_name],['Guild level',v.guild_level],['Bots in this launch',v.bots],['Launched',v.launched_at],['Group ID',v.group_id],['Status',v.status]]
  }));
}

async function loadGloryActivity(){const box=$('gloryMyActivity');if(!box)return;const r=await api('/api/ffglory/store/activity');if(!r.ok){box.textContent=r.data.error||'Could not load activity.';return}const rows=r.data.activity||[];box.innerHTML=rows.length?rows.map(a=>'<div class="ffg-log"><b>'+ffgEsc(a.action)+'</b> · '+ffgEsc(a.group_id)+'<div class="muted">'+ffgEsc(a.detail)+' · '+ffgEsc(a.created)+'</div></div>').join(''):'<div class="empty">No group activity recorded yet.</div>'}
async function gloryOwnAction(group_id,action){if(!confirm(action.toUpperCase()+' this group?'))return;const r=await api('/api/ffglory/store/group-action',{group_id,action});if(!r.ok)return toast(r.data.error||'Action failed.');if(action==='get-glory')alert(JSON.stringify(r.data,null,2));else toast('Group action completed.');loadGloryOrders()}
async function loadGloryAdminConfig(){const box=$('gloryAdminPrices');if(!box)return;box.textContent='Loading upstream balance and regions…';const r=await api('/api/ffglory/store/admin');if(!r.ok){box.textContent=r.data.error||'Could not load.';return}gloryAdminDraft=r.data.regions||[];$('gloryAdminBalance').textContent='Your FFGlory credits · Basic: '+r.data.account.basic_credits+' · Premium: '+r.data.account.premium_credits;box.innerHTML=gloryAdminDraft.map((x,i)=>'<div class="vps-row"><div style="flex:1"><b>'+ffgEsc(x.region_name)+'</b><div class="muted">'+ffgEsc(x.tier)+' · '+ffgEsc(x.region_code)+'</div></div><div style="display:flex;flex-direction:column;gap:4px"><span class="muted">Reseller Rs</span><input type="number" min="0" step="0.01" value="'+Number(x.price_rs||0)+'" style="width:120px" onchange="gloryAdminDraft['+i+'].price_rs=Number(this.value);queueGloryPriceSave()"></div><div style="display:flex;flex-direction:column;gap:4px"><span class="muted">Customer Rs</span><input type="number" min="0" step="0.01" value="'+Number(x.customer_price_rs||0)+'" style="width:120px" onchange="gloryAdminDraft['+i+'].customer_price_rs=Number(this.value);queueGloryPriceSave()"></div></div>').join('')||'No regions.';}
let gloryPriceSaveTimer=null;function queueGloryPriceSave(){$('gloryAdminMsg').textContent='Unsaved changes. Click Save Prices when you are done.'}
async function saveGloryAdminConfig(){const r=await api('/api/ffglory/store/admin',{regions:gloryAdminDraft});$('gloryAdminMsg').textContent=r.ok?'All prices saved.':(r.data.error||'Save failed.');if(r.ok){loadGloryStore()}}
setInterval(()=>{if(S&&document.getElementById('gloryshop')?.classList.contains('active')){loadGloryStore();loadGloryOrders();loadGloryActivity()}if(S&&S.role==='admin'&&document.getElementById('ffglory')?.classList.contains('active'))loadFFGlory()},20000);

/* FFGlory integration (server-side credentials; admin-only actions) */
function ffgEsc(v){return safe(String(v===undefined||v===null?'':v))}
async function loadFFGlory(){
  const status=$('ffgStatus');if(status)status.textContent='Refreshing FFGlory groups and account…';
  const r=await api('/api/ffglory/overview');
  if(!r.ok){if(status)status.textContent=r.data.error||'Could not connect to FFGlory.';return}
  const d=r.data,me=d.account||{};
  $('ffgBasic').textContent=me.basic_credits??'—';$('ffgPremium').textContent=me.premium_credits??'—';$('ffgMax').textContent=me.max_groups??'—';
  status.textContent='Connected as '+(me.username||'FFGlory account')+' · Last refresh '+new Date().toLocaleTimeString();
  const regions=(d.pricing&&d.pricing.regions)||[],sel=$('ffgRegion'),old=sel.value;
  sel.innerHTML=regions.filter(x=>x.enabled!==false).map(x=>'<option value="'+ffgEsc(x.id)+'">'+ffgEsc(x.region_name)+' ('+ffgEsc(x.region_code||x.id)+') · '+ffgEsc(x.tier)+'</option>').join('')||'<option value="">No enabled regions</option>';
  if(regions.some(x=>x.id===old))sel.value=old;
  const groups=d.groups||[];
  renderGloryGroups(groups);
  const own=d.resellerOrders||[];
  $('ffgResellerGroups').innerHTML=own.length?own.map(o=>'<div class="download-item"><div style="flex:1;min-width:180px"><b>'+ffgEsc(o.user)+' · '+ffgEsc(o.region_name)+'</b><div class="muted">Client / Clan: '+ffgEsc(o.clan_id)+' · Group: '+ffgEsc(o.group_id)+' · '+ffgEsc(o.created)+'</div>'+ffgStatusMarkup(o.status)+'</div><div class="drawer-actions"><button class="btn" onclick="ffgGroupAction(\''+ffgEsc(o.group_id)+'\',\'restart\')">Reset</button><button class="btn" onclick="ffgGroupAction(\''+ffgEsc(o.group_id)+'\',\'stop\')">Stop</button><button class="btn danger" onclick="ffgGroupAction(\''+ffgEsc(o.group_id)+'\',\'delete\')">Delete</button></div></div>').join(''):'<div class="empty">No reseller purchases recorded yet.</div>';
  const acts=d.activity||[];
  $('ffgActivity').innerHTML=acts.length?acts.map(a=>'<div class="ffg-log"><b>'+ffgEsc(a.user)+'</b> · '+ffgEsc(a.action)+' · '+ffgEsc(a.group_id)+'<div class="muted">'+ffgEsc(a.detail)+' · '+ffgEsc(a.created)+'</div></div>').join(''):'<div class="empty">No group activity recorded yet.</div>';
  const coupons=d.coupons||[];
  $('ffgCoupons').innerHTML=coupons.length?coupons.map(c=>'<div class="download-item"><div><b class="mono">'+ffgEsc(c.code)+'</b><div class="muted">Basic: '+ffgEsc(c.basic_credits)+' · Premium: '+ffgEsc(c.premium_credits)+' · '+ffgEsc(c.status)+'</div></div>'+(c.status==='active'?'<button class="btn danger" onclick="cancelFFGloryCoupon(\''+ffgEsc(c.code)+'\')">Cancel</button>':'')+'</div>').join(''):'<div class="muted">No coupons found.</div>';
  $('ffgPricing').innerHTML=regions.length?'<div class="tablewrap"><table><thead><tr><th>Region</th><th>Tier</th><th>Status</th></tr></thead><tbody>'+regions.map(x=>'<tr><td>'+ffgEsc(x.region_name)+' ('+ffgEsc(x.region_code||x.id)+')</td><td>'+ffgEsc(x.tier)+'</td><td>'+(x.enabled?'Enabled':'Disabled')+'</td></tr>').join('')+'</tbody></table></div><div class="muted" style="margin-top:8px">Basic: $'+ffgEsc(d.pricing.basic_credit_usd)+' / credit · Premium: $'+ffgEsc(d.pricing.premium_credit_usd)+' / credit</div>':'No pricing data.';
}
async function launchFFGloryGroup(){
 const region=$('ffgRegion').value,clan_id=$('ffgClan').value.trim();
 if(!region||!clan_id)return toast('Select a region and enter a clan ID.');
 if(!confirm('Launch a Glory group? FFGlory will deduct one credit.'))return;
 const r=await api('/api/ffglory/groups',{region,clan_id});
 $('ffgLaunchMsg').textContent=r.ok?'Group launched: '+(r.data.group_id||'success'):(r.data.error||'Could not launch group.');
 if(r.ok){$('ffgClan').value='';await loadFFGlory()}
}
let gloryDetailCache={};
let gloryOpen=new Set();
let gloryGroupsNow=[];
const GG_CREST='<svg viewBox="0 0 64 64" width="52" height="52"><path d="M32 4 L56 12 L56 32 C56 48 44 58 32 62 C20 58 8 48 8 32 L8 12 Z" fill="#6d28d9" stroke="#f5d0fe" stroke-width="2"/><circle cx="32" cy="30" r="11" fill="#fbbf24"/><path d="M24 22 L29 26 M40 22 L35 26" stroke="#fde68a" stroke-width="3"/></svg>';
const gpick=(o,keys)=>{for(const k of keys){if(o&&o[k]!==undefined&&o[k]!==null&&o[k]!=='')return o[k]}return undefined};
const gshow=v=>(v===undefined||v===null||v==='')?'—':ffgEsc(v);
function copyText(t){
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(()=>toast('Clan ID copied.'),()=>toast('Copy failed.'));return}
  const i=document.createElement('input');i.value=t;document.body.appendChild(i);i.select();document.execCommand('copy');i.remove();toast('Clan ID copied.');
}
function gloryGroupCard(g,det){
  const loaded=!!det; det=det||{};
  const gl=det.glory||{}, cl=det.clan||{}, dec=cl.decoded||{}, cg=cl.clan_glory||{};
  const gid=ffgEsc(g.group_id);
  const clanId=ffgEsc(g.clan_id||cl.clan_id||'');
  const clanName=String(gpick(dec,['clan_name'])||g.clan_name||'Clan');
  const initials=clanName.split(' ').filter(w=>w).map(w=>w.charAt(0)).join('').slice(0,3).toUpperCase()||'C';
  const on=/run|online|active/i.test(String(g.status||''));
  const level=gpick(dec,['clan_level'])||'1';
  const accts=(gpick(gl,['accounts'])||g.accounts||[]);
  const accountCount=accts.length||g.accounts_count||'—';
  const gg=gshow(gpick(gl,['glory','total_glory','group_glory','value'])??gpick(g,['glory']));
  const open=gloryOpen.has(g.group_id);
  const chips=accts.map(a=>typeof a==='string'?'<div class="gg-chip"><b>'+ffgEsc(a)+'</b></div>':'<div class="gg-chip"><b>'+gshow(gpick(a,['nickname','name']))+'</b><small>'+gshow(gpick(a,['account_id','id']))+'</small></div>').join('');
  const detailBody=!loaded?'<div class="gg-loading"><span></span><span></span><span></span><div class="muted">Loading details…</div></div>':(accts.length?'<div class="gg-chips">'+chips+'</div>':'<div class="muted">No account names returned by FFGlory.</div>');
  return '<div class="gg-card" data-card="'+gid+'">'+
    (on?'<div class="gg-super">★ SUPER SQUAD!</div>':'')+
    '<div class="gg-top"><div class="gg-avatar-box">'+ffgEsc(initials)+'<div class="gg-lvl">LV.'+ffgEsc(level)+'</div></div>'+
      '<div class="gg-namebox"><div class="gg-clan">'+ffgEsc(clanName)+'</div><div class="gg-sub">ID: '+clanId+' | '+ffgEsc(g.region||dec.region||'—')+'</div>'+
      '<div class="gg-copyrow"><button class="gg-copy" type="button" data-copy="'+clanId+'">Copy clan ID</button></div>'+
      '<div class="gg-label">Clan total glory</div><div class="gg-big">'+gshow(gpick(cg,['total_glory']))+'</div></div></div>'+
    '<div class="gg-stats"><div><small>Members</small><b>'+gshow(gpick(dec,['member_num']))+'/'+ffgEsc(gpick(dec,['capacity'])||20)+'</b></div><div><small>Captain</small><b>'+gshow(gpick(dec,['captain_id']))+'</b></div><div><small>Group glory</small><b>'+gg+'</b></div></div>'+
    '<div class="gg-link"><div class="gg-box"><small>Clan</small><b>'+ffgEsc(clanName)+'</b><small>Weekly glory</small><b>'+gshow(gpick(cg,['weekly_glory']))+'</b></div>'+
      '<span class="gg-conn"></span>'+
      '<div class="gg-box run"><small>Running group</small><b>#'+gid+'</b><span class="gg-gl">'+gg+' glory</span></div></div>'+
    '<div class="gg-sec">Group details &amp; controls</div>'+
    '<div class="gg-group">'+
      '<div class="gg-grp-head"><div><small>Group</small><b>'+gid+'</b></div><span class="gg-pill '+(on?'on':'off')+'"><i class="gg-dot"></i>'+(on?'RUNNING':'STOPPED')+'</span></div>'+
      '<div class="gg-grid"><div><small>Region</small><b>'+gshow(g.region||dec.region)+'</b></div><div><small>Accounts</small><b>'+ffgEsc(accountCount)+'</b></div><div><small>Uptime</small><b>'+gshow(g.uptime)+'</b></div><div><small>Last match</small><b>'+gshow(gpick(gl,['last_match','last_match_at']))+'</b></div></div>'+
      '<div class="gg-btns"><button class="btn" type="button" data-act="restart" data-gid="'+gid+'">Restart</button><button class="btn" type="button" data-act="stop" data-gid="'+gid+'">Stop</button><button class="btn" type="button" data-toggle="1" data-gid="'+gid+'">Details</button><button class="btn gg-del" type="button" data-act="delete" data-gid="'+gid+'">Delete</button></div>'+
      '<div class="gg-details'+(open?' open':'')+'">'+detailBody+'</div>'+
    '</div></div>';
}
async function fetchGloryDetail(g){
  const r=await api('/api/ffglory/group-details',{group_id:g.group_id});
  if(!r.ok)return;
  gloryDetailCache[g.group_id]=r.data;
  const el=$('ffgGroups').querySelector('[data-card="'+g.group_id+'"]');
  if(el)el.outerHTML=gloryGroupCard(g,r.data);
}
async function renderGloryGroups(groups){
  const box=$('ffgGroups');
  gloryGroupsNow=groups;
  if(!groups.length){box.innerHTML='<div class="muted">No groups running yet.</div>';return}
  const running=groups.filter(g=>/run|online|active/i.test(String(g.status||''))).length;
  const max=parseInt(($('ffgMax')||{}).textContent,10)||100;
  const pct=Math.min(100,groups.length/max*100);
  box.innerHTML='<div class="gg-cap"><span>Active groups · capacity</span><span>'+groups.length+' / '+max+'</span></div>'+
    '<div class="gg-capbar"><i style="width:'+pct+'%"></i></div>'+
    '<div class="gg-map-head"><span>CLAN · GROUP MAP</span><span>'+running+' running / '+groups.length+' groups</span></div>'+
    groups.map(g=>gloryGroupCard(g,gloryDetailCache[g.group_id])).join('');
  await Promise.all(groups.map(g=>fetchGloryDetail(g)));
}
document.addEventListener('click',e=>{
  const cp=e.target.closest('[data-copy]');
  if(cp){copyText(cp.dataset.copy);return}
  const t=e.target.closest('[data-toggle]');
  if(t){
    const gid=t.dataset.gid;
    if(gloryOpen.has(gid))gloryOpen.delete(gid);else gloryOpen.add(gid);
    t.closest('.gg-card').querySelector('.gg-details').classList.toggle('open');
    if(gloryOpen.has(gid)&&!gloryDetailCache[gid]){const g=gloryGroupsNow.find(x=>x.group_id===gid);if(g)fetchGloryDetail(g)}
    return;
  }
  const b=e.target.closest('[data-act]');
  if(b)ffgGroupAction(b.dataset.gid,b.dataset.act);
});
setInterval(()=>{
  if(document.visibilityState!=='visible'||!S||S.role!=='admin'||!$('ffgGroups'))return;
  const ae=document.activeElement;if(ae&&ae.tagName==='INPUT')return;
  if(document.querySelector('[data-dirty]'))return;
  const gm=$('gloryAdminMsg');if(gm&&gm.textContent.indexOf('Unsaved')===0)return;
  loadFFGlory();
},60000);
async function ffgGroupAction(group_id,action){
 if(['stop','restart','delete'].includes(action)&&!confirm(action.toUpperCase()+' this group?'+(action==='delete'?' This is permanent.':'')))return;
 const r=await api('/api/ffglory/group-action',{group_id,action});
 if(!r.ok)return toast(r.data.error||'FFGlory action failed.');
 if(action==='get-glory'||action==='get-clan-info')alert(JSON.stringify(r.data,null,2));else toast('FFGlory group '+action+' successful.');
 await loadFFGlory();
}
async function createFFGloryCoupon(){
 const basic_credits=Number($('ffgCouponBasic').value)||0,premium_credits=Number($('ffgCouponPremium').value)||0;
 if(basic_credits<0||basic_credits>100||premium_credits<0||premium_credits>20||basic_credits+premium_credits<1)return toast('Enter valid credits (at least one).');
 if(!confirm('Create this coupon? Credits will be deducted immediately.'))return;
 const r=await api('/api/ffglory/coupons',{basic_credits,premium_credits});
 $('ffgCouponMsg').textContent=r.ok?'Created coupon: '+((r.data.coupon||{}).code||'Success'):(r.data.error||'Could not create coupon.');
 if(r.ok)await loadFFGlory();
}
async function cancelFFGloryCoupon(code){
 if(!confirm('Cancel active coupon '+code+'?'))return;
 const r=await api('/api/ffglory/coupon-action',{code});
 if(!r.ok)return toast(r.data.error||'Could not cancel coupon.');
 toast('Coupon cancelled and credits refunded.');await loadFFGlory();
}


/* ===== personal dashboard ===== */
let mdFilter='all',mdData=null;
const mdTime=t=>fmtTime(String(t||'').replace(' ','T'));
async function loadMyDash(){
  const r=await api('/api/my/analytics');
  if(!r.ok)return toast(r.data.error||'Could not load your dashboard.');
  mdData=r.data;renderMyDash();
}
function renderMyDash(){
  const d=mdData;if(!d)return;
  const roleName=d.role==='admin'?'Administrator':d.role==='financial'?'Financial admin':d.role==='reseller'?'Reseller':'Customer';
  $('mdRole').textContent='Role: '+roleName;
  $('mdWeek').textContent=money(d.spent_week);
  $('mdOrders').textContent=d.orders_week;
  $('mdTotal').textContent=money(d.spent_total);
  $('mdTopups').textContent=money(d.topups_total);
  $('mdPending').textContent=d.pending_topups;
  $('mdBal').textContent=money(d.balance);
  const max=Math.max(1,...d.days.map(x=>x.spent));
  $('mdBars').innerHTML=d.days.map(x=>{
    const label=new Date(x.date+'T00:00:00').toLocaleDateString('en-US',{weekday:'short'});
    const h=x.spent?Math.max(4,Math.round(x.spent/max*100)):2;
    return '<div class="md-bar"><em>'+(x.spent?money(x.spent):'')+'</em><i style="height:'+h+'%"></i><small>'+label+'</small></div>';
  }).join('');
  renderMyList();
}
function renderMyList(){
  if(!mdData)return;
  const items=mdData.activity.filter(a=>mdFilter==='all'||a.group===mdFilter);
  $('mdList').innerHTML=items.length?items.map(a=>{
    const cls=a.amount<0?'md-neg':'md-pos';
    const status=a.status&&a.status!=='done'?' · '+safe(a.status):'';
    return '<div class="md-row"><div><b>'+safe(a.title)+'</b><small>'+safe(mdTime(a.time))+status+'</small></div><div class="md-amt '+cls+'">'+(a.amount<0?'−':'+')+money(Math.abs(a.amount))+'</div></div>';
  }).join(''):'<div class="muted">No activity yet.</div>';
}
document.querySelectorAll('.md-f').forEach(b=>b.addEventListener('click',()=>{
  mdFilter=b.dataset.f;
  document.querySelectorAll('.md-f').forEach(x=>x.classList.toggle('active',x===b));
  renderMyList();
}));

/* ===== accounts: menu by role, avatar, register, profile, role changes ===== */
function applyAccountUI(){
  if(!S||!current)return;
  const cust=S.role==='customer';
  const allowed=['vps','gloryshop','topup','profile','mydash'];
  document.querySelectorAll('#settingsMenu .mi[data-page]').forEach(b=>{
    if(b.classList.contains('admin-only')||b.classList.contains('staff-only'))return;
    b.style.display=(!cust||allowed.includes(b.dataset.page))?'':'none';
  });
  document.querySelectorAll('#settingsMenu .drawer-section').forEach(h=>{
    if(h.classList.contains('admin-only')||h.classList.contains('staff-only'))return;
    h.style.display=cust?'none':'';
  });
  document.querySelectorAll('#nav button[data-page]').forEach(b=>{
    if(b.classList.contains('admin-only')||b.classList.contains('staff-only'))return;
    b.style.display=(!cust||allowed.includes(b.dataset.page))?'':'none';
  });
  const genOk=!cust&&(S.role==='admin'||S.inventoryTotal===undefined||S.inventoryTotal>0);
  document.querySelectorAll('[data-page="generator"]').forEach(b=>b.style.display=genOk?'':'none');
  setAvatar($('drawerAvatar'),S.avatar,S.name);
}
function setAvatar(el,pic,name){
  if(pic){el.textContent='';el.style.backgroundImage='url('+pic+')';el.style.backgroundSize='cover';el.style.backgroundPosition='center'}
  else{el.style.backgroundImage='';el.textContent=(name||'?').replace(/^[^A-Za-z0-9]+/,'').charAt(0).toUpperCase()||'?'}
}
let authMode='login';
function authTab(mode){
  authMode=mode==='register'?'register':'login';
  const reg=authMode==='register';
  $('loginForm').classList.toggle('hidden',reg);
  $('registerForm').classList.toggle('hidden',!reg);
  $('loginMode').textContent=reg?'REGISTER':'LOGIN';
  $('authCorner').textContent=reg?'LOGIN':'REGISTER';
}
$('registerForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const name=$('regName').value.trim(),email=$('regEmail').value.trim(),pass=$('regPass').value,pass2=$('regPass2').value;
  if(pass!==pass2)return toast('Passwords do not match.');
  const btn=$('regSubmit');btn.disabled=true;
  try{
    const r=await api('/api/register',{name,email,pass});
    if(!r.ok)return toast(r.data.error||'Could not create account.');
    $('registerForm').reset();
    $('loginName').value=name;$('loginPass').value=pass;
    authTab('login');
    toast('Account created. Signing you in…');
    $('loginForm').requestSubmit();
  }finally{btn.disabled=false}
});
let profAvatarData=null;
function loadProfile(){
  if(!S)return;
  $('profName').value=S.name||'';
  $('profEmail').value=S.email||'';
  $('profCur').value='';$('profNew').value='';$('profMsg').textContent='';
  $('profShowName').textContent=S.name||'';
  $('profShowRole').textContent=S.role==='admin'?'Administrator':(S.role==='financial'?'Financial admin':(S.sub?'Subreseller':(S.role==='reseller'?'Reseller':'Customer')));
  setAvatar($('profAvatarBig'),S.avatar,S.name);
  profAvatarData=null;$('profPic').value='';$('profPreview').removeAttribute('src');$('profPreview').style.display='none';
}
function profFile(){
  const f=$('profPic').files[0];if(!f)return;
  if(!f.type.startsWith('image/'))return toast('Choose an image file.');
  const img=new Image();
  img.onload=()=>{
    const s=Math.min(1,256/Math.max(img.width||1,img.height||1));
    const cv=document.createElement('canvas');
    cv.width=Math.max(1,Math.round(img.width*s));cv.height=Math.max(1,Math.round(img.height*s));
    cv.getContext('2d').drawImage(img,0,0,cv.width,cv.height);
    profAvatarData=cv.toDataURL('image/jpeg',0.85);
    $('profPreview').src=profAvatarData;$('profPreview').style.display='block';
    URL.revokeObjectURL(img.src);
  };
  img.onerror=()=>{profAvatarData=null;$('profPic').value='';toast('This photo format is not supported here. Please choose a JPG or PNG.')};
  img.src=URL.createObjectURL(f);
}
function profRemovePic(){profAvatarData='';$('profPic').value='';$('profPreview').removeAttribute('src');$('profPreview').style.display='none'}
async function saveProfile(){
  const data={currentPass:$('profCur').value,newName:$('profName').value.trim(),email:$('profEmail').value.trim(),newPass:$('profNew').value};
  if(profAvatarData!==null)data.avatar=profAvatarData;
  const r=await api('/api/profile',data);
  if(!r.ok){$('profMsg').textContent=r.data.error||'Could not save.';return}
  const sess=loadSession();if(sess){sess.name=r.data.name;localStorage.setItem(SESSION_KEY,JSON.stringify(sess))}
  current.name=r.data.name;
  profAvatarData=null;
  toast('Profile saved.');
  await refresh(false);
  loadProfile();
  $('profMsg').textContent='Saved.';
}
async function createSubreseller(){
  const r=await api('/api/subresellers',{name:$('subName').value.trim(),pass:$('subPass').value});
  $('subMsg').textContent=r.ok?'Sub-reseller created.':(r.data.error||'Could not create sub-reseller.');
  if(r.ok){$('subName').value='';$('subPass').value='';loadSubs()}
}
async function loadSubs(){
  const r=await api('/api/my/subs');
  if(!r.ok){$('subList').textContent=r.data.error||'Could not load.';return}
  const subs=r.data.subs||[],items=r.data.items||[],sp=r.data.sub_prices||[];
  const cur=CUR==='LKR'?'LKR':'$';
  $('subAmtCur').textContent=cur;$('subPriceCur').textContent=cur;
  const lim=r.data.limit==null?-1:r.data.limit;
  $('subCurHint').textContent=(CUR==='LKR'?'All amounts are in LKR (Rs).':'All amounts are in USD ($).')+' Sub-resellers: '+(r.data.count||0)+' of '+(lim<0?'unlimited':lim)+'.';
  $('subList').innerHTML=subs.length?subs.map(s=>'<div class="download-item"><div><b>'+safe(s.name)+'</b><div class="muted">Balance '+money(s.coins)+'</div></div></div>').join(''):'<div class="empty">No sub-resellers yet.</div>';
  const opts=subs.map(s=>'<option value="'+safe(s.name)+'">'+safe(s.name)+'</option>').join('');
  $('subSendTo').innerHTML=opts;$('subPriceWho').innerHTML=opts;
  $('subPriceItem').innerHTML=items.map(i=>'<option value="'+safe(i.product)+'|'+safe(i.duration)+'" data-cost="'+Number(i.cost)+'">'+safe(i.product)+' · '+safe(i.duration)+' (your cost '+money(i.cost)+')</option>').join('');
  $('subPriceList').innerHTML=sp.length?sp.map(p=>'<div class="download-item"><div><b>'+safe(p.sub)+'</b> · '+safe(p.product)+' · '+safe(p.duration)+'<div class="muted">Sub price '+money(p.amount)+'</div></div><div class="mykeys-actions"><button class="btn" type="button" onclick="editSubPrice(\''+encodeURIComponent(p.sub)+'\',\''+encodeURIComponent(p.product)+'\',\''+encodeURIComponent(p.duration)+'\','+Number(p.amount)+')">Edit</button><button class="btn danger" type="button" onclick="removeSubPrice(\''+encodeURIComponent(p.sub)+'\',\''+encodeURIComponent(p.product)+'\',\''+encodeURIComponent(p.duration)+'\')">Remove</button></div></div>').join(''):'<div class="empty">No sub-reseller prices yet.</div>';
  subPriceFill();
}
function subPriceFill(){
  const o=$('subPriceItem').selectedOptions[0];
  if(o)$('subPriceAmt').value=dispNum(Number(o.dataset.cost));
}
function editSubPrice(encSub,encProd,encDur,amount){
  $('subPriceWho').value=decodeURIComponent(encSub);
  const key=decodeURIComponent(encProd)+'|'+decodeURIComponent(encDur);
  $('subPriceItem').value=key;
  $('subPriceAmt').value=dispNum(amount);
  $('subPriceMsg').textContent='Change the price and press Save price.';
}
async function sendToSub(){
  const amount=fromDisp($('subSendAmt').value);
  if(!(amount>0))return toast('Enter a valid amount.');
  const r=await api('/api/transfer',{to:$('subSendTo').value,amount,note:$('subSendNote').value.trim()});
  toast(r.ok?'Money sent.':(r.data.error||'Transfer failed.'));
  if(r.ok){$('subSendAmt').value='';$('subSendNote').value='';await refresh(true);loadSubs()}
}
async function saveSubPrice(){
  const [product,duration]=($('subPriceItem').value||'|').split('|');
  const r=await api('/api/sub-prices',{sub:$('subPriceWho').value,product,duration,amount:fromDisp($('subPriceAmt').value)});
  $('subPriceMsg').textContent=r.ok?'Price saved.':(r.data.error||'Could not save price.');
  if(r.ok)loadSubs();
}
async function removeSubPrice(encSub,encProd,encDur){
  if(!confirm('Remove this price? The sub-reseller cannot buy this item until a price is set again.'))return;
  const r=await api('/api/sub-prices',{sub:decodeURIComponent(encSub),product:decodeURIComponent(encProd),duration:decodeURIComponent(encDur)},'DELETE');
  toast(r.ok?'Price removed.':(r.data.error||'Could not remove price.'));
  if(r.ok)loadSubs();
}
async function loadAccounts(){
  const r=await api('/api/admin/accounts');
  if(!r.ok){$('acctRows').textContent=r.data.error||'Could not load accounts.';return}
  const rows=r.data.accounts||[];
  $('acctRows').innerHTML=rows.length?rows.map(a=>'<div class="download-item"><div><b>'+safe(a.name)+'</b><div class="muted">'+safe(a.role)+(a.parent?' · under '+safe(a.parent):'')+' · '+a.subs+' sub-reseller(s) · Balance '+money(a.coins)+'</div></div><button class="btn" type="button" onclick="showAccount(\''+encodeURIComponent(a.name)+'\')">View</button></div>').join(''):'<div class="empty">No accounts.</div>';
}
async function saveAccountEdit(enc){
  const name=decodeURIComponent(enc);
  const body={name,newName:$('acctNewName').value.trim(),email:$('acctEmail').value.trim()};
  if($('acctSubLimit'))body.subLimit=Number($('acctSubLimit').value||-1);
  if($('acctTopupLimit'))body.topupLimit=fromDisp($('acctTopupLimit').value||'0');
  if($('acctDlLock'))body.downloadLocked=$('acctDlLock').checked;
  const r=await api('/api/admin/account',body);
  toast(r.ok?'Account saved.':(r.data.error||'Could not save account.'));
  if(r.ok){await loadAccounts();await showAccount(encodeURIComponent(r.data.name))}
}
async function showAccount(enc){
  const name=decodeURIComponent(enc);
  const r=await api('/api/admin/accounts?name='+encodeURIComponent(name));
  const box=$('acctDetail');box.style.display='';
  if(!r.ok){box.innerHTML='<div class="empty">'+safe(r.data.error||'Could not load account.')+'</div>';return}
  const a=r.data.account,prices=r.data.prices||{},txs=r.data.transactions||[],subs=r.data.subs||[];
  box.innerHTML='<h2>'+safe(a.name)+'</h2>'
    +'<h3>Edit account</h3><div class="field"><label>Username</label><input id="acctNewName" maxlength="30" value="'+safe(a.name)+'"></div><div class="field"><label>Email</label><input id="acctEmail" maxlength="120" value="'+safe(a.email||'')+'"></div>'
    +(a.role==='reseller'||a.role==='subreseller'?'<div class="field"><label>Sub-reseller limit (-1 = unlimited)</label><input id="acctSubLimit" type="number" step="1" min="-1" value="'+Number(a.sub_limit==null?-1:a.sub_limit)+'"></div>':'')
    +(a.role!=='admin'?'<div class="field"><label>Top-up limit total (0 = no limit)</label><input id="acctTopupLimit" type="number" min="0" step="0.01" value="'+dispNum(Number(a.topup_limit||0))+'"><div class="muted">Used so far: '+money(r.data.topup_used||0)+'</div></div><label style="display:flex;gap:8px;align-items:center;margin:8px 0"><input id="acctDlLock" type="checkbox"'+(a.download_locked?' checked':'')+'> Lock downloads for this account</label>':'')
    +'<button class="btn primary wide" type="button" onclick="saveAccountEdit(\''+encodeURIComponent(a.name)+'\')">Save changes</button>'
    +'<div class="muted">'+safe(a.role)+(a.parent?' · under '+safe(a.parent):'')+' · Balance '+money(a.coins)+'</div>'
    +'<h3>Sub-resellers</h3>'+(subs.length?subs.map(x=>'<div>'+safe(x)+'</div>').join(''):'<div class="empty">None</div>')
    +'<h3>Prices</h3>'+(Object.keys(prices).length?Object.entries(prices).map(([k,v])=>'<div class="vps-row"><span>'+safe(k)+'</span><b>'+money(v)+'</b></div>').join(''):'<div class="empty">No prices set</div>')
    +'<h3>Transactions</h3>'+(txs.length?txs.map(t=>'<div class="ffg-log"><b>'+safe(t.kind)+'</b> · '+money(t.amount)+(t.counterparty?' · '+safe(t.counterparty):'')+'<div class="muted">'+safe(t.time)+' · admin share '+money(t.admin_share||0)+' · margin '+money(t.margin||0)+(t.note?' · '+safe(t.note):'')+'</div></div>').join(''):'<div class="empty">No transactions</div>');
}
setInterval(async()=>{
  if(document.visibilityState!=='visible'||!current||!token)return;
  await refresh(true);
  const p=document.querySelector('.page.active')?.id;
  if(p==='gloryshop')loadGloryOrders();
  if(p==='subres')loadSubs();
  if(p==='accounts')loadAccounts();
  if(p==='likes')loadLikes();
  if(p==='likesadmin')loadLikesAdmin();
},10000);
let likesCooldownUntil=0,likesCooldownTimer=null;
function likesCoolingDown(){return Date.now()<likesCooldownUntil}
function likesApplyLock(){
  const left=Math.max(0,Math.ceil((likesCooldownUntil-Date.now())/1000));
  document.querySelectorAll('[data-likes-action]').forEach(b=>{
    if(left>0){
      if(!b.dataset.oldText)b.dataset.oldText=b.textContent;
      b.disabled=true;b.textContent='Wait '+left+'s';
    }else if(b.dataset.oldText){
      b.disabled=false;b.textContent=b.dataset.oldText;delete b.dataset.oldText;
    }
  });
  if(left<=0&&likesCooldownTimer){clearInterval(likesCooldownTimer);likesCooldownTimer=null}
}
function likesStartCooldown(sec){
  likesCooldownUntil=Date.now()+sec*1000;
  likesApplyLock();
  if(!likesCooldownTimer)likesCooldownTimer=setInterval(likesApplyLock,250);
}
async function likesDone(msg){
  toast(msg);
  await refresh(true);
  await loadLikes();
}
async function downloadLikesReceipt(id){
  const resp=await fetch('/api/likes/receipt/'+encodeURIComponent(id)+'/pdf',{headers:{'X-Token':token}});
  if(!resp.ok){let j={};try{j=await resp.json()}catch(e){}return toast(j.error||'Could not make the receipt.')}
  const url=URL.createObjectURL(await resp.blob());
  const a=document.createElement('a');a.href=url;a.download='receipt-'+id+'.pdf';document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),4000);
}
let likesMeta=null;
function likesNextDelivery(){
  const now=new Date();
  const t=new Date(Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate(),22,0,0));
  if(t<=now)t.setUTCDate(t.getUTCDate()+1);
  return t;
}
function likesRenderOptions(){
  if(!likesMeta)return;
  const pack=$('likePack').value||'100',dsel=$('likeDays'),keep=dsel.value||'1';
  dsel.innerHTML=[1,3,7,15,30].map(n=>{
    const total=n===1?likesMeta.prices[pack]:likesMeta.sub_prices[pack]*n;
    return '<option value="'+n+'">'+(n===1?'1 day · one-time':n+' days · subscription')+' · '+money(total)+'</option>';
  }).join('');
  dsel.value=keep;
}
function likesUpdateSummary(){
  if(!likesMeta)return;
  likesRenderOptions();
  const pack=$('likePack').value||'100',days=Number($('likeDays').value||1);
  let txt;
  if(days===1){
    txt='One-time: '+pack+' likes are sent now. You pay '+money(likesMeta.prices[pack])+'.';
  }else{
    const total=likesMeta.sub_prices[pack]*days;
    const ends=new Date(Date.now()+days*864e5).toLocaleDateString();
    txt='Subscription: '+pack+' likes every day for '+days+' days. You pay '+money(total)+' now. If the UID has not had likes today, the first delivery is sent right away. After that, every day at 04:00 BD time (next: '+likesNextDelivery().toLocaleString()+'). Ends about '+ends+'.';
  }
  $('likeSummary').textContent=txt;
}
async function loadLikeMeta(){
  const m=await api('/api/likes/meta');
  if(!m.ok)return;
  likesMeta=m.data;
  const pk=$('likePack'),pprev=pk.value||'100';
  pk.innerHTML='<option value="100">100 likes</option><option value="200">200 likes</option>';
  pk.value=pprev;
  likesUpdateSummary();
}
async function likesCheckId(){
  const uid=$('likeUid').value.trim(),box=$('likeCheck');
  box.style.display='';
  const r=await api('/api/likes/check-id?uid='+encodeURIComponent(uid));
  if(!r.ok){box.textContent=r.data.error||'Could not check this ID.';return}
  const i=r.data.info||{};
  const can=i.eligible_now?'Yes, likes can be sent now.':('Not yet. Eligible again at '+(i.eligible_at||'—')+' (about '+(i.hours_until_eligible||0)+' hours).');
  box.innerHTML='<b>'+ffgEsc(i.name||i.player_name||'Player')+'</b> · UID '+ffgEsc(i.uid||uid)+'<br>Current likes: '+ffgEsc(i.current_likes)+'<br>Can receive likes now: '+ffgEsc(can)+'<br>Likes in the last 24 hours: '+ffgEsc(i.likes_delivered_last_24h)+' · Capacity left: '+ffgEsc(i.remaining_likes_capacity)+(i.last_received_at?'<br>Last received: '+ffgEsc(i.last_received_at):'');
}
async function likesHistory(){
  const uid=$('histUid').value.trim()||$('likeUid').value.trim(),out=$('histOut');
  const r=await api('/api/likes/uid-stats?uid='+encodeURIComponent(uid)+'&days='+encodeURIComponent($('histDays').value));
  if(!r.ok){out.textContent=r.data.error||'Could not load history.';return}
  const st=r.data.stats||{},rows=(st.daily||[]).map(d=>'<tr><td>'+ffgEsc(d.date)+'</td><td>'+ffgEsc(d.likes)+'</td><td>'+ffgEsc(d.requests)+'</td><td>'+ffgEsc(d.subscription_likes)+'</td><td>'+ffgEsc(d.manual_likes)+'</td></tr>').join(''),sub=st.subscription;
  out.innerHTML='<div class="notice">Total likes: '+ffgEsc(st.total_likes)+' over '+ffgEsc(st.days)+' days</div>'
    +(rows?'<table class="kv-table"><tr><th>Date</th><th>Likes</th><th>Requests</th><th>Subscription</th><th>Manual</th></tr>'+rows+'</table>':'<div class="empty">No likes in this period.</div>')
    +(sub?'<div class="notice">Subscription: '+ffgEsc(sub.status_label)+' · '+ffgEsc(sub.likes_per_day)+' per day · sent '+ffgEsc(sub.days_sent)+' of '+ffgEsc(sub.total_days)+' · remaining '+ffgEsc(sub.days_remaining)+' · next '+ffgEsc(sub.next_send_at)+'</div>':'');
}
async function likesSubmit(){
  if(likesCoolingDown())return;
  const uid=$('likeUid').value.trim(),pack=$('likePack').value,days=Number($('likeDays').value||1);
  likesStartCooldown(10);
  if(days===1){
    const r=await api('/api/likes/buy',{uid,pack});
    if(r.ok){$('likeMsg').textContent='Likes sent. Before '+r.data.likes_before+', after '+r.data.likes_after+'. Order '+r.data.order_id;return likesDone('Likes sent.')}
    $('likeMsg').textContent=r.data.error||'Could not send likes.';
    return;
  }
  const r=await api('/api/likes/subscribe',{uid,pack,days});
  if(r.ok){$('likeMsg').textContent='Subscription started. Order '+r.data.order_id;return likesDone('Subscription started.')}
  $('likeMsg').textContent=r.data.error||'Could not subscribe.';
}
async function likesCancel(uid){
  if(likesCoolingDown())return;
  if(!confirm('Cancel this subscription? Days already paid are not refunded.'))return;
  likesStartCooldown(10);
  const r=await api('/api/likes/cancel',{uid});
  if(r.ok)return likesDone('Subscription cancelled.');
  toast(r.data.error||'Could not cancel.');
}
async function loadLikes(){
  const pSubs=api('/api/likes/subscriptions'),pOrders=api('/api/likes/orders');
  await loadLikeMeta();
  const subs=await pSubs;
  const items=subs.ok?(subs.data.subscriptions||[]):[];
  const nx=likesNextDelivery().toLocaleString();
  $('likeSubs').innerHTML=items.length?items.map(it=>{
    const o=it.order,a=it.api||{};
    const ends=(()=>{try{const d=new Date(String(o.created).replace(' ','T'));d.setDate(d.getDate()+Number(o.days||0));return d.toLocaleDateString()}catch(e){return '—'}})();
    const apiRows=Object.entries(a).filter(([k,v])=>v!==null&&typeof v!=='object').map(([k,v])=>'<tr><td>'+ffgEsc(k.replace(/_/g,' '))+'</td><td>'+ffgEsc(String(v))+'</td></tr>').join('');
    return '<div class="download-item" style="display:block"><div><b>UID '+ffgEsc(o.uid)+'</b> · '+ffgEsc(o.server)+'<div class="muted">'+ffgEsc(o.pack)+' likes per day · '+ffgEsc(o.days)+' days · started '+ffgEsc(o.created)+' · ends '+ffgEsc(o.end_at||ends)+'</div><div class="muted">Next delivery: '+ffgEsc(nx)+' (04:00 BD time)</div></div>'
      +(apiRows?'<table class="kv-table">'+apiRows+'</table>':'<div class="muted">'+(subs.data.api_error?ffgEsc(subs.data.api_error):'No live details from the API yet.')+'</div>')
      +'<div class="mykeys-actions"><button class="btn" type="button" onclick="openLikesInvoice(\''+ffgEsc(o.id)+'\')">Invoice</button><button class="btn" type="button" onclick="downloadLikesReceipt(\''+ffgEsc(o.id)+'\')">Receipt PDF</button><button data-likes-action class="btn danger" type="button" onclick="likesCancel(\''+ffgEsc(o.uid)+'\')">Cancel</button></div></div>';
  }).join(''):'<div class="empty">No active subscriptions.</div>';
  const r=await pOrders;
  if(!r.ok){$('likeOrders').textContent=r.data.error||'Could not load orders.';return}
  const rows=r.data.orders||[];
  $('likeOrders').innerHTML=rows.length?rows.map(o=>'<div class="download-item"><div><b>'+ffgEsc(o.id)+'</b><div class="muted">'+ffgEsc(o.created)+' · UID '+ffgEsc(o.uid)+' · '+ffgEsc(o.server)+' · '+(o.kind==='subscribe'?'Subscription':ffgEsc(o.pack)+' likes')+'</div></div><div class="mykeys-actions"><button class="btn" type="button" onclick="openLikesDetails(\''+ffgEsc(o.id)+'\')">Details</button><button class="btn" type="button" onclick="openLikesInvoice(\''+ffgEsc(o.id)+'\')">Invoice</button><button class="btn" type="button" onclick="downloadLikesReceipt(\''+ffgEsc(o.id)+'\')">Receipt PDF</button></div></div>').join(''):'<div class="empty">No orders yet.</div>';
}
async function loadLikesAdmin(){
  if(!$('likesDay').value)$('likesDay').value=new Date().toLocaleDateString('en-CA');
  const r=await api('/api/admin/likes?day='+encodeURIComponent($('likesDay').value));
  if(!r.ok){$('likesTotals').textContent=r.data.error||'Could not load the report.';return}
  const d=r.data,usage=d.api_status&&d.api_status.usage?d.api_status.usage:null;
  $('likesKpis').innerHTML=[
    ['Like orders today',d.totals.orders],['Likes given today',d.totals.likes_given],['Charged today',money(d.totals.charged)],
    ['Active subscriptions',d.active_count],['API used today',usage&&usage.used_today!=null?usage.used_today:'—'],['API remaining today',usage&&usage.remaining_today!=null?usage.remaining_today:'—']
  ].map(([k,v])=>'<div class="kpi-card"><div class="muted">'+ffgEsc(k)+'</div><b>'+ffgEsc(String(v))+'</b></div>').join('');
  $('likesTotals').textContent='Day '+d.day;
  $('likesAdminOrders').innerHTML=d.orders.length?d.orders.map(o=>'<div class="download-item"><div><b>'+ffgEsc(o.id)+'</b><div class="muted">'+ffgEsc(o.created)+' · '+ffgEsc(o.user)+' ('+ffgEsc(o.seller_role)+') · UID '+ffgEsc(o.uid)+' '+ffgEsc(o.nickname||'')+'</div><div class="muted">'+(o.kind==='subscribe'?'Subscription '+ffgEsc(o.pack)+'/day x '+ffgEsc(o.days)+' days · '+ffgEsc(o.status):ffgEsc(o.pack)+' likes · before '+ffgEsc(o.likes_before)+' · after '+ffgEsc(o.likes_after)+' · given '+ffgEsc(o.likes_given))+' · server '+ffgEsc(o.server)+'</div></div><div class="mykeys-actions"><button class="btn" type="button" onclick="openLikesInvoice(\''+ffgEsc(o.id)+'\')">Invoice</button><button class="btn" type="button" onclick="downloadLikesReceipt(\''+ffgEsc(o.id)+'\')">Receipt PDF</button></div></div>').join(''):'<div class="empty">No orders on this day.</div>';
  $('likesAdminSubs').innerHTML=d.active_subscriptions.length?d.active_subscriptions.map(o=>'<div class="download-item"><div><b>UID '+ffgEsc(o.uid)+'</b><div class="muted">'+ffgEsc(o.user)+' · '+ffgEsc(o.pack)+'/day · '+ffgEsc(o.days)+' days · since '+ffgEsc(o.created)+' · '+ffgEsc(o.server)+'</div></div><button class="btn danger" type="button" onclick="likesCancel(\''+ffgEsc(o.uid)+'\')">Cancel</button></div>').join(''):'<div class="empty">No active subscriptions.</div>';
  const st=d.api_status||{},acc=st.account||{},us=st.usage||{},bill=st.billing||{},due=(st.monthly_billing||[]).filter(x=>x.payment_status==='due');
  $('likesApiInfo').textContent=d.api_status_error?('Account: '+d.api_status_error)
    :('Account: '+(acc.name||'-')+' · '+(acc.user_type||'-')+(us.prepaid_balance_display?' · Balance '+us.prepaid_balance_display:'')+(bill.rate_per_group_use!=null?' · Rate per use '+bill.rate_per_group_use:'')+(due.length?' · Due: '+due.map(x=>x.month_label+' '+x.amount).join(', '):''))
    +'\nMembers: '+(d.api_members_error?d.api_members_error:JSON.stringify(d.api_members||{}));
  const rolesNames=[['customer','Customers'],['reseller','Resellers'],['subreseller','Sub-resellers']];
  const cell=(rk,f)=>'<td><input id="lp_'+rk+'_'+f+'" type="number" min="0" step="0.01" value="'+dispNum(d.prices[rk][f])+'" style="width:90px"></td>';
  $('lpTable').innerHTML='<table class="kv-table"><tr><th>Role</th><th>100 likes</th><th>200 likes</th><th>Per day, 100</th><th>Per day, 200</th></tr>'
    +rolesNames.map(([rk,label])=>'<tr><td>'+label+'</td>'+cell(rk,'price_100')+cell(rk,'price_200')+cell(rk,'sub_price_100')+cell(rk,'sub_price_200')+'</tr>').join('')+'</table>';
}
async function saveLikesPrices(){
  const roles={};
  ['customer','reseller','subreseller'].forEach(rk=>{roles[rk]={};['price_100','price_200','sub_price_100','sub_price_200'].forEach(f=>{roles[rk][f]=fromDisp($('lp_'+rk+'_'+f).value||'0')})});
  const r=await api('/api/admin/likes/prices',{roles});
  $('lpMsg').textContent=r.ok?'Prices saved.':(r.data.error||'Could not save.');
}
async function openLikesDetails(id){
  const win=window.open('','_blank');
  const r=await api('/api/likes/order/'+encodeURIComponent(id));
  if(!r.ok){if(win)win.close();return toast(r.data.error||'Could not load the details.')}
  const o=r.data.order,raw=o.raw;
  const rows=Object.entries(o).filter(([k])=>k!=='raw').map(([k,v])=>'<tr><td>'+ffgEsc(k.replace(/_/g,' '))+'</td><td>'+(v===null||v===undefined||v===''?'—':ffgEsc(String(v)))+'</td></tr>').join('');
  const html='<!doctype html><html><head><meta charset="utf-8"><title>Order '+ffgEsc(o.id)+'</title><style>body{font-family:Segoe UI,Arial,sans-serif;background:#f4f1fb;margin:0;padding:24px;color:#1f1733}.card{max-width:860px;margin:0 auto;background:#fff;border-radius:16px;padding:24px;box-shadow:0 10px 40px rgba(60,20,120,.15)}h1{margin:0 0 6px;font-size:22px;color:#4c1d95}code{font-family:Consolas,Menlo,monospace;font-weight:800}table{width:100%;border-collapse:collapse;margin-top:14px}td{padding:9px 6px;border-bottom:1px solid #ece8f7;font-size:14px;word-break:break-word}td:first-child{color:#6b5b95;width:34%;text-transform:capitalize}pre{background:#f5f3ff;padding:14px;border-radius:12px;overflow:auto;font-size:12px}</style></head><body><div class="card"><h1>Order details</h1><div>ID: <code>'+ffgEsc(o.id)+'</code></div><table>'+rows+'</table><h3>Full API response</h3><pre>'+ffgEsc(raw?JSON.stringify(raw,null,2):'No API response was saved for this order.')+'</pre></div></body></html>';
  if(win){win.document.open();win.document.write(html);win.document.close()}
}
async function openLikesInvoice(id){
  const win=window.open('','_blank');
  const r=await api('/api/likes/invoice/'+encodeURIComponent(id));
  if(!r.ok){if(win)win.close();return toast(r.data.error||'Could not create invoice.')}
  const v=r.data.invoice,sub=String(v.description||'').indexOf('Subscription')===0;
  openInvoiceWindow(win,invoicePage({
    title:'Likes invoice',idLabel:'ORDER ID',number:v.invoice_no,date:v.date,website:v.website,
    footer:'Thank you for your business.',
    meta:[['Seller',v.seller],['Role',v.seller_role],['Server',v.server],['Player UID',v.uid],['Player name',v.nickname]],
    highlights:sub?[]:[{cls:'before',label:'Likes before',value:v.likes_before},{cls:'after',label:'Likes after',value:v.likes_after}],
    rows:[['Service',v.description],['Likes given',v.likes_given],['Status',v.status]]
  }));
}

async function changeRole(){
  const name=$('roleUser').value,role=$('roleNew').value;
  if(!name)return toast('Choose a user.');
  if(!confirm('Change '+name+' to '+role+'? They will be signed out and must sign in again.'))return;
  const r=await api('/api/admin/role',{name,role});
  $('roleMsg').textContent=r.ok?'Role changed. They must sign in again.':(r.data.error||'Could not change role.');
  if(r.ok){toast('Role changed.');await refresh(false)}
}

document.querySelectorAll('.lx-links a').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();toast(a.textContent+' page: add the link in the code.')}));
</script>
</body>
</html>
'''

def tx():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return closing(c)

def money(x):
    return round(float(x or 0), 6)

def now_sl():
    return datetime.now(SL_TZ)

def sl_stamp():
    return now_sl().strftime('%Y-%m-%d %H:%M')

def lkr(usd):
    return 'Rs {:,.2f}'.format(float(usd or 0) * USD_LKR_RATE)

def init_db():
    with tx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, pass TEXT, role TEXT, coins REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS prices(reseller TEXT, product TEXT, duration TEXT, amount REAL,
            PRIMARY KEY(reseller, product, duration));
        CREATE TABLE IF NOT EXISTS inventory(id TEXT PRIMARY KEY, product TEXT, duration TEXT, key TEXT);
        CREATE TABLE IF NOT EXISTS assigned(id TEXT PRIMARY KEY, product TEXT, duration TEXT, key TEXT,
            owner TEXT, date TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT, created INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS products(name TEXT PRIMARY KEY, pos INTEGER);
        CREATE TABLE IF NOT EXISTS durations(label TEXT PRIMARY KEY, amount INTEGER, unit TEXT,
            price REAL, pos INTEGER);
        CREATE TABLE IF NOT EXISTS product_prices(product TEXT, duration TEXT, price REAL,
            PRIMARY KEY(product, duration));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS transactions(id TEXT PRIMARY KEY, time TEXT, user TEXT, kind TEXT,
            amount REAL, product TEXT, duration TEXT, qty INTEGER, by TEXT, keys TEXT, balance REAL, note TEXT);
        CREATE TABLE IF NOT EXISTS ffglory_orders(id TEXT PRIMARY KEY, user TEXT, region_id TEXT, region_name TEXT, tier TEXT, clan_id TEXT, group_id TEXT, price REAL, status TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS ffglory_activity(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, user TEXT, actor TEXT, role TEXT, group_id TEXT, action TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS likes_orders(id TEXT PRIMARY KEY, created TEXT, user TEXT, seller_role TEXT, uid TEXT, nickname TEXT, server TEXT, kind TEXT, pack TEXT, days INTEGER, likes_before INTEGER, likes_after INTEGER, likes_given INTEGER, charged REAL, status TEXT, note TEXT);
        CREATE TABLE IF NOT EXISTS ffglory_invoices(id TEXT PRIMARY KEY, invoice_no TEXT UNIQUE, user TEXT, group_id TEXT UNIQUE, created TEXT, data TEXT);
        CREATE TABLE IF NOT EXISTS topup_requests(id TEXT PRIMARY KEY, user TEXT, amount REAL, method TEXT,
            reference TEXT, status TEXT DEFAULT 'pending', created TEXT, screenshot BLOB,
            screenshot_name TEXT, screenshot_type TEXT, reviewed_by TEXT, reviewed_at TEXT, admin_note TEXT);
        CREATE TABLE IF NOT EXISTS support_tickets(id TEXT PRIMARY KEY, user TEXT, subject TEXT, category TEXT,
            status TEXT DEFAULT 'open', created TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS support_messages(id TEXT PRIMARY KEY, ticket_id TEXT, sender TEXT,
            role TEXT, message TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, user TEXT, role TEXT,
            event TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS downloads(id TEXT PRIMARY KEY, title TEXT, product TEXT, url TEXT,
            file_data BLOB, file_name TEXT, file_type TEXT, created TEXT);
        """)
        try:
            c.execute('ALTER TABLE sessions ADD COLUMN created INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
        try:
            c.execute('ALTER TABLE users ADD COLUMN plain TEXT DEFAULT ""')
        except sqlite3.OperationalError:
            pass
        for stmt in ("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''",
                     "ALTER TABLE users ADD COLUMN avatar TEXT DEFAULT ''"):
            try:
                c.execute(stmt)
            except sqlite3.OperationalError:
                pass
        for stmt in ("ALTER TABLE likes_orders ADD COLUMN balance_before REAL",
                     "ALTER TABLE likes_orders ADD COLUMN balance_after REAL",
                     "ALTER TABLE likes_orders ADD COLUMN raw TEXT",
                     "ALTER TABLE likes_orders ADD COLUMN upstream_id TEXT",
                     "ALTER TABLE likes_orders ADD COLUMN region TEXT",
                     "ALTER TABLE likes_orders ADD COLUMN end_at TEXT",
                     "ALTER TABLE likes_orders ADD COLUMN days_remaining INTEGER",
                     "ALTER TABLE likes_orders ADD COLUMN requested_by TEXT",
                     "ALTER TABLE downloads ADD COLUMN tier INTEGER DEFAULT 0",
                     "ALTER TABLE users ADD COLUMN sub_limit INTEGER DEFAULT -1",
                     "ALTER TABLE users ADD COLUMN download_locked INTEGER DEFAULT 0",
                     "ALTER TABLE users ADD COLUMN topup_limit REAL DEFAULT 0",
                     "ALTER TABLE users ADD COLUMN parent TEXT DEFAULT ''",
                     "ALTER TABLE transactions ADD COLUMN admin_share REAL DEFAULT 0",
                     "ALTER TABLE transactions ADD COLUMN margin REAL DEFAULT 0",
                     "ALTER TABLE transactions ADD COLUMN counterparty TEXT DEFAULT ''"):
            try:
                c.execute(stmt)
            except sqlite3.OperationalError:
                pass
        OLD_ADMIN = '-@ShadowXcheatZz'
        if (c.execute('SELECT 1 FROM users WHERE name = ?', (OLD_ADMIN,)).fetchone()
                and not c.execute('SELECT 1 FROM users WHERE name = ?', (DEFAULT_ADMIN_USER,)).fetchone()):
            for table, col in (('users', 'name'), ('sessions', 'name'), ('transactions', 'user'),
                               ('transactions', 'by'), ('assigned', 'owner'), ('prices', 'reseller'),
                               ('topup_requests', 'user'), ('support_tickets', 'user'),
                               ('support_messages', 'sender'), ('activity', 'user'),
                               ('ffglory_activity', 'user'), ('ffglory_activity', 'actor')):
                try:
                    c.execute(f'UPDATE {table} SET {col} = ? WHERE {col} = ?', (DEFAULT_ADMIN_USER, OLD_ADMIN))
                except sqlite3.OperationalError:
                    pass
        if not c.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
            admin_user = os.environ.get('ADMIN_USER', '').strip() or DEFAULT_ADMIN_USER
            env_pass = os.environ.get('ADMIN_PASS', '')
            admin_hash = generate_password_hash(env_pass) if env_pass else DEFAULT_ADMIN_PASS_HASH
            c.execute('INSERT INTO users(name, pass, role, coins) VALUES(?,?,?,?)', (admin_user, admin_hash, 'admin', 0))
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('payment_instructions','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('support_email','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('discord_hook_orders','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('discord_hook_online','')")
        c.commit()

init_db()

def body():
    raw = request.get_data(cache=True)
    if raw[:2] == b'\x1f\x8b':
        import gzip
        try:
            raw = gzip.decompress(raw)
            return json.loads(raw.decode('utf-8')) or {}
        except Exception:
            return {}
    return request.get_json(silent=True) or {}

def current_user():
    t = request.headers.get('X-Token', '')
    if not t:
        return None
    with tx() as c:
        r = c.execute('SELECT s.token, s.created, u.name, u.role FROM sessions s '
                      'JOIN users u ON u.name = s.name WHERE s.token = ?', (t,)).fetchone()
        if not r:
            return None
        if int(time.time()) - int(r['created'] or 0) > SESSION_SECONDS:
            c.execute('DELETE FROM sessions WHERE token = ?', (t,))
            c.commit()
            return None
        return r

def unlock_state(c, name):
    total = money(c.execute("SELECT COALESCE(SUM(amount),0) FROM topup_requests WHERE user = ? AND status = 'approved'",
                            (name,)).fetchone()[0])
    r = c.execute("SELECT value FROM settings WHERE key = 'topup_unlock_step'").fetchone()
    try:
        step = float(r['value']) if r else 10.0
    except (TypeError, ValueError):
        step = 10.0
    if step <= 0:
        step = 10.0
    row = c.execute('SELECT download_locked FROM users WHERE name = ?', (name,)).fetchone()
    return {'level': int(total // step), 'total': total, 'step': step,
            'account_locked': bool(row and row['download_locked'])}

def need(role=None):
    u = current_user()
    if not u:
        return None, (jsonify({'error': 'Please sign in again.'}), 401)
    if role and u['role'] != role:
        return None, (jsonify({'error': 'Not allowed.'}), 403)
    return u, None

PERM_KEYS = ['products', 'subs', 'keys', 'resellers', 'balance', 'prices']
DEFAULT_FIN_PERMS = {'products': True, 'subs': True, 'keys': False, 'resellers': False, 'balance': False, 'prices': False}

def fin_perms(c):
    row = c.execute("SELECT value FROM settings WHERE key='financial_perms'").fetchone()
    try:
        saved = json.loads(row['value']) if row and row['value'] else {}
    except Exception:
        saved = {}
    return {k: bool(saved.get(k, DEFAULT_FIN_PERMS[k])) for k in PERM_KEYS}

def need_perm(perm):
    u, err = need()
    if err:
        return None, err
    if u['role'] == 'admin':
        return u, None
    if u['role'] == 'financial':
        with tx() as c:
            if fin_perms(c)[perm]:
                return u, None
    return None, (jsonify({'error': 'Your financial admin account is not allowed to do this.'}), 403)

def price_for(c, reseller, product, duration):
    r = c.execute('SELECT amount FROM prices WHERE reseller=? AND product=? AND duration=?',
                  (reseller, product, duration)).fetchone()
    if r:
        return money(r['amount'])
    p = c.execute('SELECT price FROM product_prices WHERE product=? AND duration=?',
                  (product, duration)).fetchone()
    return money(p['price']) if p else None

def price_map(c, reseller):
    return {f"{p['product']}|{p['duration']}": money(p['amount']) for p in
            c.execute('SELECT product, duration, amount FROM prices WHERE reseller=?', (reseller,))}

def catalog(c):
    products = [r['name'] for r in c.execute('SELECT name FROM products ORDER BY pos, name')]
    details = [dict(r) for r in c.execute('SELECT label, amount, unit, price FROM durations ORDER BY pos, rowid')]
    details.sort(key=lambda d: (UNITS.index(d['unit']) if d['unit'] in UNITS else 99, d['amount'] or 0))
    return products, details

def valid_pair(c, product, duration):
    return (c.execute('SELECT 1 FROM products WHERE name = ?', (product,)).fetchone() is not None
            and c.execute('SELECT 1 FROM durations WHERE label = ?', (duration,)).fetchone() is not None)

def build_label(amount, unit):
    if unit not in UNITS:
        raise ValueError('bad unit')
    if unit == 'Lifetime':
        return 'Lifetime', 0
    n = int(amount)
    if n < 1 or n > 9999:
        raise ValueError('bad amount')
    return f"{n} {unit}" + ('' if n == 1 else 's'), n

def record_tx(c, user, kind, amount, by, product='', duration='', qty=0, keys='', note='',
              admin_share=0, margin=0, counterparty=''):
    bal = c.execute('SELECT coins FROM users WHERE name = ?', (user,)).fetchone()['coins']
    c.execute('INSERT INTO transactions(id,time,user,kind,amount,product,duration,qty,by,keys,balance,note,'
              'admin_share,margin,counterparty) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
              (uuid.uuid4().hex, sl_stamp(), user, kind, money(amount),
               product, duration, qty, by, keys, money(bal), note,
               money(admin_share), money(margin), counterparty))


# ---------- Discord notifications (2 webhooks) ----------
HOOK_KEYS = {'orders': 'discord_hook_orders', 'online': 'discord_hook_online', 'backup': 'discord_hook_backup'}
HOOK_LABELS = {'orders': 'Payments & orders', 'online': 'Online activity', 'backup': 'Backup'}
HOOK_RE = re.compile(r'^https://(?:(?:ptb|canary)\.)?(?:discord|discordapp)\.com/api(?:/v\d+)?/webhooks/\d+/[\w-]+/?$')
COLORS = {'green': 0x22C55E, 'red': 0xFF3B5C, 'purple': 0x8B5CF6, 'amber': 0xF59E0B, 'blue': 0x38BDF8, 'grey': 0x94A3B8}

def sl_pretty():
    return now_sl().strftime('%a %d %b %Y, %I:%M:%S %p') + ' (Sri Lanka)'

def get_hook(kind):
    try:
        with tx() as c:
            r = c.execute('SELECT value FROM settings WHERE key=?', (HOOK_KEYS[kind],)).fetchone()
        return (r['value'] if r else '') or ''
    except Exception:
        return ''

def _post_hook(hook, payload):
    req = urllib.request.Request(hook, data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': 'DiscordBot (shadowx-dashboard, 1.0)'})
    urllib.request.urlopen(req, timeout=8).read()

def discord_send(kind, title, fields, color='purple', sync=False):
    """Send one embed. Runs in a background thread so the dashboard never waits on Discord."""
    hook = get_hook(kind)
    if not hook:
        return (False, 'No webhook saved.') if sync else None
    fields = list(fields) + [('🕒 Time', sl_pretty())]
    payload = {'username': 'ShadowXcheatZz Dashboard',
               'embeds': [{'title': title, 'color': COLORS.get(color, COLORS['purple']),
                           'fields': [{'name': n, 'value': (str(v) or '-')[:900], 'inline': i}
                                      for n, v, i in [(f[0], f[1], (f[2] if len(f) > 2 else True)) for f in fields]]}]}
    if sync:
        try:
            _post_hook(hook, payload)
            return True, 'Sent.'
        except Exception as e:
            return False, 'Discord refused the message: ' + str(e)[:120]
    def run():
        try:
            _post_hook(hook, payload)
        except Exception as e:
            app.logger.warning('Discord webhook failed: %s', e)
    threading.Thread(target=run, daemon=True).start()

def log_activity(user, role, event, detail=''):
    try:
        with tx() as c:
            c.execute('INSERT INTO activity(time,user,role,event,detail) VALUES(?,?,?,?,?)',
                      (sl_stamp(), user, role, event, detail[:200]))
            c.execute('DELETE FROM activity WHERE id < (SELECT MAX(id) FROM activity) - 5000')
            c.commit()
    except Exception as e:
        app.logger.warning('activity log failed: %s', e)

def touch_presence(name, role):
    """Mark the user as seen; announce them if they were away (or never seen since the server started)."""
    now = time.time()
    last = LAST_SEEN.get(name)
    LAST_SEEN[name] = now
    if last is None or now - last > AWAY_SECONDS:
        log_activity(name, role, 'online', 'Opened the dashboard')
        discord_send('online', '🟢 ' + name + ' is online',
                     [('👤 User', name), ('🎭 Role', role.title()), ('📍 Status', 'Using the dashboard now')], 'green')

def is_maintenance(c):
    r = c.execute("SELECT value FROM settings WHERE key='maintenance'").fetchone()
    return bool(r and r['value'] == '1')

@app.route('/api/status')
def status():
    with tx() as c:
        return jsonify({'maintenance': is_maintenance(c)})

@app.route('/api/maintenance', methods=['POST'])
def set_maintenance():
    u, err = need('admin')
    if err:
        return err
    on = bool(body().get('on'))
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('maintenance', '1' if on else '0'))
        c.commit()
    discord_send('orders', '🛠️ Maintenance ' + ('ON' if on else 'OFF'), [('🛡️ By', u['name'])], 'amber' if on else 'green')
    return jsonify({'ok': True, 'maintenance': on})


# FFGlory API proxy. The private account key is read only from the hosting environment.
# It is never embedded in INDEX_HTML or returned by any dashboard endpoint.
FFGLORY_BASE = 'https://ffglory.pro'
FFGLORY_MASTER_KEY = '22e15fc938aef0cf08bff1a4dd7a4aaa'
FFGLORY_HTTP_TIMEOUT = 8


def ffglory_request(method, path, payload=None):
    key = os.environ.get('FFGLORY_API_KEY', '').strip()
    if not key:
        raise RuntimeError('FFGlory is not configured. Add FFGLORY_API_KEY in your hosting environment, then restart the app.')

    from urllib.parse import urlencode
    method = str(method).upper()
    if method not in ('GET', 'POST'):
        raise RuntimeError('Unsupported FFGlory request method.')
    if not path.startswith('/api/') or path.startswith('//'):
        raise RuntimeError('Invalid FFGlory API path.')

    # FFGlory requires the account key as api_key and its published shared key in x-api-key.
    url = FFGLORY_BASE + path + '?' + urlencode({'api_key': key})
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        'x-api-key': FFGLORY_MASTER_KEY,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'ShadowXcheatZz-Dashboard/1.0'
    })
    try:
        with urllib.request.urlopen(req, timeout=FFGLORY_HTTP_TIMEOUT) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise RuntimeError('FFGlory returned an unexpectedly large response.')
            if not raw:
                return {}
            try:
                parsed = json.loads(raw.decode('utf-8', 'replace'))
            except (TypeError, ValueError):
                raise RuntimeError('FFGlory returned an invalid response. Please try again.')
            return parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read(64 * 1024).decode('utf-8', 'replace')
        try:
            detail = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            detail = {}
        message = detail.get('error') if isinstance(detail, dict) else None
        if not message:
            message = 'FFGlory rejected the request (HTTP %s).' % exc.code
        raise ValueError(str(message)[:240])
    except (TimeoutError, urllib.error.URLError, OSError):
        raise RuntimeError('Could not reach FFGlory in time. Check the API service and try again.')


def log_ffglory_activity(c, user, actor, role, group_id, action, detail=''):
    c.execute('INSERT INTO ffglory_activity(created,user,actor,role,group_id,action,detail) VALUES(?,?,?,?,?,?,?)',
              (sl_stamp(), str(user or ''), str(actor or ''), str(role or ''), str(group_id or ''), str(action or '')[:40], str(detail or '')[:500]))

GLORY_PURCHASE_LOCK = threading.Lock()
def _glory_store_config(c):
    row=c.execute("SELECT value FROM settings WHERE key='ffglory_store_config'").fetchone()
    try:return json.loads(row['value']) if row and row['value'] else {}
    except Exception:return {}
def _glory_public_regions(pricing,config,role='reseller'):
    result=[]
    for r in pricing.get('regions',[]) if isinstance(pricing,dict) else []:
        rid=str(r.get('id') or ''); saved=config.get(rid,{})
        if not rid or r.get('enabled') is False or saved.get('enabled',True) is False:continue
        raw=saved.get('customer_price_rs',saved.get('price_rs',0)) if role=='customer' else saved.get('price_rs',0)
        price=money(raw)
        if price<=0:continue
        result.append({'id':rid,'region_name':str(r.get('region_name') or rid),'region_code':str(r.get('region_code') or rid),'tier':str(r.get('tier') or 'basic').lower(),'price_rs':price})
    return result
@app.route('/api/ffglory/store')
def ffglory_store_catalog():
    u,err=need()
    if err:return err
    try:
        pricing=ffglory_request('GET','/api/pricing')
        with tx() as c:
            config=_glory_store_config(c)
            regions=_glory_public_regions(pricing,config,u['role'])
            for rg in regions:
                n=c.execute('SELECT value FROM settings WHERE key = ?',('glory_notice:'+str(rg.get('id')),)).fetchone()
                rg['notice']=n['value'] if n and n['value'] else ''
        return jsonify({'regions':regions})
    except (RuntimeError,ValueError) as exc:return jsonify({'error':str(exc)}),502
@app.route('/api/ffglory/store/notice',methods=['POST'])
def ffglory_region_notice():
    u,err=need('admin')
    if err:return err
    d=body()
    rid=str(d.get('region_id') or '').strip()[:80]
    msg=str(d.get('message') or '').strip()[:300]
    if not rid:return jsonify({'error':'Choose a region.'}),400
    set_setting('glory_notice:'+rid,msg)
    return jsonify({'ok':True})
@app.route('/api/ffglory/store/admin',methods=['GET','POST'])
def ffglory_store_admin():
    u,err=need('admin')
    if err:return err
    if request.method=='GET':
        try:
            with ThreadPoolExecutor(max_workers=2) as ex:
                fa=ex.submit(ffglory_request,'GET','/api/auth/me');fp=ex.submit(ffglory_request,'GET','/api/pricing')
                account=fa.result(timeout=FFGLORY_HTTP_TIMEOUT+2);pricing=fp.result(timeout=FFGLORY_HTTP_TIMEOUT+2)
            with tx() as c:config=_glory_store_config(c)
            regions=[]
            for r in pricing.get('regions',[]):
                rid=str(r.get('id') or '');saved=config.get(rid,{})
                regions.append({'id':rid,'region_name':r.get('region_name') or rid,'region_code':r.get('region_code') or rid,'tier':str(r.get('tier') or 'basic').lower(),'enabled':bool(saved.get('enabled',r.get('enabled',True)) and r.get('enabled',True)),'price_rs':money(saved.get('price_rs',0)),'customer_price_rs':money(saved.get('customer_price_rs',saved.get('price_rs',0)))})
            return jsonify({'account':{'basic_credits':account.get('basic_credits',0),'premium_credits':account.get('premium_credits',0)},'regions':regions})
        except (RuntimeError,ValueError,TimeoutError) as exc:return jsonify({'error':str(exc)}),502
    rows=body().get('regions')
    if not isinstance(rows,list) or len(rows)>300:return jsonify({'error':'Invalid region list.'}),400
    try:pricing=ffglory_request('GET','/api/pricing')
    except (RuntimeError,ValueError) as exc:return jsonify({'error':str(exc)}),502
    known={str(r.get('id')) for r in pricing.get('regions',[]) if r.get('id')};saved={}
    for row in rows:
        if not isinstance(row,dict):return jsonify({'error':'Invalid region row.'}),400
        rid=str(row.get('id') or '')
        try:price=float(row.get('price_rs'))
        except (TypeError,ValueError):return jsonify({'error':'Enter valid prices.'}),400
        if rid not in known or price<0 or price>100000000:return jsonify({'error':'Invalid region or price.'}),400
        try:cprice=float(row.get('customer_price_rs'))
        except (TypeError,ValueError):cprice=price
        if cprice<0 or cprice>100000000:return jsonify({'error':'Enter valid customer prices.'}),400
        saved[rid]={'enabled':bool(row.get('enabled')),'price_rs':round(price,2),'customer_price_rs':round(cprice,2)}
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',('ffglory_store_config',json.dumps(saved)));c.commit()
    return jsonify({'ok':True})
@app.route('/api/ffglory/store/buy',methods=['POST'])
def ffglory_store_buy():
    u,err=need()
    if err:return err
    if u['role'] not in ('reseller','customer'):return jsonify({'error':'Only reseller and customer accounts can buy from the Glory Store.'}),403
    d=body();region=str(d.get('region') or '').strip();clan=str(d.get('clan_id') or '').strip();rid=str(d.get('request_id') or '')[:80]
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',region) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',clan) or not rid:return jsonify({'error':'Enter valid region and clan ID.'}),400
    with GLORY_PURCHASE_LOCK:
        try:
            with tx() as c:
                c.execute('BEGIN IMMEDIATE')
                old=c.execute('SELECT * FROM ffglory_orders WHERE id=?',(rid,)).fetchone()
                if old:
                    if old['user']!=u['name']:return jsonify({'error':'Invalid request ID.'}),409
                    return jsonify({'ok':True,'group_id':old['group_id'],'charged':old['price'],'duplicate':True})
                pricing=ffglory_request('GET','/api/pricing');account=ffglory_request('GET','/api/auth/me')
                reg=next((r for r in pricing.get('regions',[]) if str(r.get('id'))==region and r.get('enabled',True)),None)
                if not reg:return jsonify({'error':'Region unavailable.'}),400
                cfg=_glory_store_config(c);saved=cfg.get(region,{})
                if not saved or not saved.get('enabled'):return jsonify({'error':'Admin has disabled this region.'}),400
                price=money(saved.get('customer_price_rs',saved.get('price_rs')) if u['role']=='customer' else saved.get('price_rs'))
                if price<=0:return jsonify({'error':'Admin has not set a selling price.'}),400
                tier=str(reg.get('tier') or 'basic').lower();field='premium_credits' if tier=='premium' else 'basic_credits'
                if int(account.get(field) or 0)<1:return jsonify({'error':'Admin FFGlory '+tier+' credits are empty. Your wallet was not charged.'}),409
                wallet=c.execute("SELECT coins FROM users WHERE name=?",(u['name'],)).fetchone()
                if not wallet:return jsonify({'error':'Reseller wallet not found.'}),404
                if money(wallet['coins'])<price:return jsonify({'error':'Insufficient dashboard wallet. Required Rs '+format(price,',.2f')+'. No money was deducted.'}),400
                result=ffglory_request('POST','/api/client/auto-clan-group',{'region':region,'clan_id':clan})
                if not isinstance(result,dict) or result.get('success') is not True or not result.get('group_id'):raise RuntimeError('FFGlory did not confirm the launch. Wallet was not charged.')
                group=str(result['group_id'])[:120]
                c.execute("UPDATE users SET coins=coins-? WHERE name=? AND coins>=?",(price,u['name'],price))
                if c.rowcount!=1:raise RuntimeError('Wallet update failed after upstream launch. Contact admin and provide group ID '+group+'.')
                record_tx(c,u['name'],'ffglory',-price,u['name'],str(reg.get('region_name') or region),tier,1,group,note='FFGlory group '+group)
                c.execute('INSERT INTO ffglory_orders VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,u['name'],region,str(reg.get('region_name') or region),tier,clan,group,price,'running',sl_stamp()))
                log_ffglory_activity(c,u['name'],u['name'],u['role'],group,'launch','Launched '+str(reg.get('region_name') or region)+' · Clan '+clan)
                c.commit()
                bal=c.execute('SELECT coins FROM users WHERE name=?',(u['name'],)).fetchone()['coins']
                return jsonify({'ok':True,'group_id':group,'charged':price,'wallet':money(bal)})
        except (RuntimeError,ValueError,TimeoutError) as exc:return jsonify({'error':str(exc)}),502
        except sqlite3.Error:app.logger.exception('FFGlory store purchase failed');return jsonify({'error':'Could not safely record purchase. Contact admin before retrying.'}),500
@app.route('/api/ffglory/store/orders')
def ffglory_store_orders():
    u,err=need()
    if err:return err
    # Refresh status from the documented List My Groups endpoint when available.
    # Keep the locally saved order/history usable if the upstream service is temporarily offline.
    try:
        remote=ffglory_request('GET','/api/client/my-groups')
        if isinstance(remote,list):
            remote_by_id={str(g.get('group_id')):str(g.get('status') or 'unknown') for g in remote if isinstance(g,dict) and g.get('group_id')}
            with tx() as c:
                owned=c.execute('SELECT group_id,status FROM ffglory_orders WHERE user=?',(u['name'],)).fetchall()
                for row in owned:
                    if row['group_id'] in remote_by_id:
                        c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=? AND user=?',(remote_by_id[row['group_id']],row['group_id'],u['name']))
                    elif row['status'] not in ('deleted','stopped'):
                        c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=? AND user=?',('offline',row['group_id'],u['name']))
                c.commit()
    except (RuntimeError,ValueError):
        pass
    with tx() as c:
        rows=c.execute('SELECT * FROM ffglory_orders WHERE user=? ORDER BY created DESC LIMIT 100',(u['name'],)).fetchall()
    return jsonify({'orders':[dict(r) for r in rows]})
LIKES_BASE = os.environ.get('UCBOT_BASE', 'https://fflikes.ucbot.net').rstrip('/')
LIKES_SERVERS = ['BD']
LIKES_TIMEOUT = 15
LIKES_LAST_ACTION = {}
LIKES_GUARD = threading.Lock()
LIKES_CACHE = {}
LIKES_CACHE_SECONDS = 20

def likes_setting(c, key, default='0'):
    r = c.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
    try:
        return float(r['value']) if r and r['value'] not in (None, '') else float(default)
    except (TypeError, ValueError):
        return float(default)

def likes_request(path, params=None):
    import urllib.parse, urllib.request, urllib.error
    key = os.environ.get('UCBOT_API_KEY', '').strip()
    if not key:
        return None, 'The likes service is not set up yet. Ask the admin.'
    q = dict(params or {})
    q['api_key'] = key
    url = LIKES_BASE + path + '?' + urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method='GET', headers={'Accept': 'application/json'}),
                                    timeout=LIKES_TIMEOUT) as resp:
            text = resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        text = e.read().decode('utf-8', 'replace')
    except Exception:
        return None, 'The likes service is unreachable right now. You were not charged.'
    try:
        data = json.loads(text)
    except ValueError:
        return None, 'The likes service sent an unexpected answer. You were not charged.'
    return data, None

def likes_server_list(c):
    r = c.execute("SELECT value FROM settings WHERE key = 'likes_servers'").fetchone()
    raw = (r['value'] if r and r['value'] else 'BD')
    out = []
    for part in str(raw).split(','):
        code = part.strip().upper()
        if code and code not in out:
            out.append(code)
    return out or ['BD']

def likes_servers_now():
    with tx() as c:
        return likes_server_list(c)

def likes_role_key(c, name, role):
    if role == 'customer' or role == 'financial' or role == 'admin':
        return 'customer'
    row = c.execute('SELECT parent FROM users WHERE name = ?', (name,)).fetchone()
    if row and row['parent']:
        return 'subreseller'
    return 'reseller'

def likes_price(c, rk, kind, pack):
    v = likes_setting(c, 'likes_%s_%s_%s' % (kind, rk, pack), 0)
    if v <= 0:
        v = likes_setting(c, 'likes_%s_%s' % (kind, pack), 0)
    return money(v)

def likes_pdf(lines):
    def esc(t):
        return str(t).encode('latin-1', 'replace').decode('latin-1').replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    body_lines = ['BT', '/F1 12 Tf', '16 TL', '50 790 Td']
    for ln in lines:
        body_lines.append('(' + esc(ln) + ') Tj T*')
    body_lines.append('ET')
    stream = '\n'.join(body_lines).encode('latin-1')
    objs = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
        b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out = b'%PDF-1.4\n'
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += str(i).encode() + b' 0 obj\n' + o + b'\nendobj\n'
    xref = len(out)
    out += ('xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)).encode()
    for off in offsets:
        out += ('%010d 00000 n \n' % off).encode()
    out += ('trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, xref)).encode()
    return out

def likes_receipt_pdf_bytes(o, website=''):
    def esc(t):
        return str(t).encode('latin-1', 'replace').decode('latin-1').replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    def short(t, n=44):
        t = '-' if t is None or t == '' else str(t)
        return t if len(t) <= n else t[:n - 3] + '...'
    ops = []
    def rect(x, y, w, h, c):
        ops.append('%.3f %.3f %.3f rg %d %d %d %d re f' % (c[0], c[1], c[2], x, y, w, h))
    def text(font, size, x, y, t, c=(0.12, 0.09, 0.2)):
        ops.append('BT /%s %d Tf %.3f %.3f %.3f rg %d %d Td (%s) Tj ET' % (font, size, c[0], c[1], c[2], x, y, esc(t)))
    purple = (0.486, 0.227, 0.929)
    rect(0, 772, 595, 70, purple)
    text('F2', 24, 40, 800, 'RECEIPT', (1, 1, 1))
    text('F1', 11, 40, 782, 'Receipt No: ' + short(o['id'], 60), (0.93, 0.91, 1))
    rect(40, 690, 515, 58, (0.95, 0.94, 0.99))
    text('F2', 9, 56, 728, 'ORDER ID', (0.42, 0.23, 0.72))
    text('F3', 19, 56, 700, o['id'], (0.3, 0.1, 0.6))
    text('F1', 11, 40, 668, 'Date: ' + short(o['created'], 40), (0.42, 0.37, 0.58))
    text('F1', 11, 300, 668, 'Seller: ' + short(str(o['user']) + ' (' + str(o['seller_role']) + ')', 40), (0.42, 0.37, 0.58))
    if o['kind'] != 'subscribe':
        rect(40, 548, 240, 92, (0.93, 0.95, 1.0))
        rect(315, 548, 240, 92, (0.86, 0.97, 0.9))
        text('F2', 10, 56, 620, 'LIKES BEFORE', (0.22, 0.25, 0.6))
        text('F2', 30, 56, 572, str(o['likes_before'] if o['likes_before'] is not None else '-'), (0.19, 0.2, 0.55))
        text('F2', 10, 331, 620, 'LIKES AFTER', (0.09, 0.4, 0.2))
        text('F2', 30, 331, 572, str(o['likes_after'] if o['likes_after'] is not None else '-'), (0.08, 0.36, 0.18))
        text('F2', 22, 286, 596, '->', (0.486, 0.227, 0.929))
    if o['kind'] == 'subscribe':
        service = 'Subscription: ' + str(o['pack']) + ' likes per day for ' + str(o['days']) + ' days'
    else:
        service = str(o['pack']) + ' likes'
    details = [('Service', service), ('Server', o['server']), ('Player UID', o['uid']),
               ('Player name', o['nickname'] or '-'), ('Likes given', o['likes_given'] if o['likes_given'] is not None else '-'),
               ('Status', o['status'])]
    y = 510
    for label, value in details:
        text('F1', 10, 40, y, label, (0.42, 0.37, 0.58))
        text('F2', 11, 170, y, short(value, 60))
        rect(40, y - 8, 515, 0.6, (0.9, 0.89, 0.95))
        y -= 26
    rect(40, 62, 515, 0.8, (0.85, 0.83, 0.92))
    text('F1', 10, 40, 46, 'Thank you for your business.', (0.42, 0.37, 0.58))
    if website:
        text('F1', 9, 40, 32, short(website, 80), (0.55, 0.5, 0.7))
    return likes_pdf_build('\n'.join(ops).encode('latin-1', 'replace'))

def likes_pdf_build(stream):
    objs = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> >>',
        b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>',
    ]
    out = b'%PDF-1.4\n'
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += str(i).encode() + b' 0 obj\n' + o + b'\nendobj\n'
    xref = len(out)
    out += ('xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)).encode()
    for off in offsets:
        out += ('%010d 00000 n \n' % off).encode()
    out += ('trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, xref)).encode()
    return out

def likes_rate_check(name, seconds=10):
    now = time.time()
    with LIKES_GUARD:
        last = LIKES_LAST_ACTION.get(name, 0)
        if now - last < seconds:
            return int(seconds - (now - last)) + 1
        LIKES_LAST_ACTION[name] = now
    return 0

def likes_cached(path, params=None):
    key = (path, tuple(sorted((params or {}).items())))
    hit = LIKES_CACHE.get(key)
    if hit and time.time() - hit[0] < LIKES_CACHE_SECONDS:
        return hit[1], hit[2]
    data, err = likes_request(path, params)
    if not err:
        LIKES_CACHE[key] = (time.time(), data, err)
    return data, err

def likes_seller_role(c, name, role):
    if role == 'admin':
        return 'Admin'
    row = c.execute('SELECT parent FROM users WHERE name = ?', (name,)).fetchone()
    return 'Sub-reseller' if row and row['parent'] else ('Reseller' if role == 'reseller' else 'Customer')

def likes_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None

def likes_order_dict(r):
    return {k: r[k] for k in r.keys()}

@app.route('/api/likes/buy', methods=['POST'])
def likes_buy():
    u, err = need()
    if err:
        return err
    wait = likes_rate_check(u['name'])
    if wait:
        return jsonify({'error': 'Please wait ' + str(wait) + ' seconds before the next request.'}), 429
    d = body()
    uid = str(d.get('uid') or '').strip()
    pack = str(d.get('pack') or '100')
    server = 'BD'
    if not re.fullmatch(r'\d{7,15}', uid):
        return jsonify({'error': 'Player UID must be 7 to 15 digits.'}), 400
    if pack not in ('100', '200'):
        return jsonify({'error': 'Choose 100 or 200 likes.'}), 400
    with tx() as c:
        rk = likes_role_key(c, u['name'], u['role'])
        price = likes_price(c, rk, 'price', pack)
        if price <= 0:
            return jsonify({'error': 'The admin has not set a price for this pack yet.'}), 400
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if money(me['coins']) < price:
            return jsonify({'error': 'Insufficient balance.'}), 400
        role_label = likes_seller_role(c, u['name'], u['role'])
    path = '/like' if pack == '100' else '/like200'
    data, perr = likes_request(path, {'uid': uid})
    if perr:
        return jsonify({'error': perr}), 503
    res = data.get('data') if isinstance(data, dict) and isinstance(data.get('data'), dict) else {}
    if not (isinstance(data, dict) and data.get('success') and res.get('status') == 1):
        msg = (data.get('error') if isinstance(data, dict) else None) or 'No likes were given. You were not charged.'
        return jsonify({'error': str(msg)}), 400
    before = likes_int(res.get('LikesbeforeCommand'))
    after = likes_int(res.get('LikesafterCommand'))
    given = likes_int(res.get('LikesGivenByAPI'))
    order_id = 'LK' + uuid.uuid4().hex[:10].upper()
    with tx() as c:
        bal_before = money(c.execute('SELECT coins FROM users WHERE name = ?', (u['name'],)).fetchone()['coins'])
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (price, u['name']))
        record_tx(c, u['name'], 'likes', -price, u['name'], note='Likes ' + pack + ' for ' + uid)
        c.execute('INSERT INTO likes_orders(id,created,user,seller_role,uid,nickname,server,kind,pack,days,likes_before,likes_after,likes_given,charged,status,note) '
                  'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (order_id, sl_stamp(), u['name'], role_label, uid, str(res.get('PlayerNickname') or ''), str(res.get('server_name') or server),
                   'likes', pack, None, before, after, given, price, 'delivered', ''))
        c.execute('UPDATE likes_orders SET balance_before = ?, balance_after = ?, raw = ?, region = ?, requested_by = ? WHERE id = ?',
                  (bal_before, money(bal_before - price), json.dumps(data, default=str), str(res.get('server_name') or ''),
                   u['name'], order_id))
        c.commit()
    return jsonify({'ok': True, 'order_id': order_id, 'likes_before': before, 'likes_after': after, 'likes_given': given})

@app.route('/api/likes/subscribe', methods=['POST'])
def likes_subscribe():
    u, err = need()
    if err:
        return err
    wait = likes_rate_check(u['name'])
    if wait:
        return jsonify({'error': 'Please wait ' + str(wait) + ' seconds before the next request.'}), 429
    d = body()
    uid = str(d.get('uid') or '').strip()
    pack = str(d.get('pack') or '100')
    days = likes_int(d.get('days'))
    server = 'BD'
    if not re.fullmatch(r'\d{7,15}', uid):
        return jsonify({'error': 'Player UID must be 7 to 15 digits.'}), 400
    if pack not in ('100', '200'):
        return jsonify({'error': 'Choose 100 or 200 likes per day.'}), 400
    if days is None or days < 1 or days > 365:
        return jsonify({'error': 'Days must be between 1 and 365.'}), 400
    with tx() as c:
        rk = likes_role_key(c, u['name'], u['role'])
        per_day = likes_price(c, rk, 'sub_price', pack)
        if per_day <= 0:
            return jsonify({'error': 'The admin has not set a subscription price for this pack yet.'}), 400
        total = money(per_day * days)
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if money(me['coins']) < total:
            return jsonify({'error': 'Insufficient balance.'}), 400
        role_label = likes_seller_role(c, u['name'], u['role'])
    data, perr = likes_request('/subscribe', {'uid': uid, 'days': days, 'likes': pack})
    if perr:
        return jsonify({'error': perr}), 503
    if not (isinstance(data, dict) and data.get('success')):
        msg = (data.get('error') if isinstance(data, dict) else None) or 'The subscription was not created. You were not charged.'
        return jsonify({'error': str(msg)}), 400
    res = data.get('data') if isinstance(data.get('data'), dict) else {}
    order_id = 'LK' + uuid.uuid4().hex[:10].upper()
    with tx() as c:
        bal_before = money(c.execute('SELECT coins FROM users WHERE name = ?', (u['name'],)).fetchone()['coins'])
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (total, u['name']))
        record_tx(c, u['name'], 'likes', -total, u['name'], note='Subscription ' + pack + '/day x ' + str(days) + ' days for ' + uid)
        c.execute('INSERT INTO likes_orders(id,created,user,seller_role,uid,nickname,server,kind,pack,days,likes_before,likes_after,likes_given,charged,status,note) '
                  'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (order_id, sl_stamp(), u['name'], role_label, uid, '', 'Auto (by UID)', 'subscribe', pack, days,
                   None, None, None, total, 'active', str(res.get('message') or '')[:200]))
        end_at = (now_sl() + timedelta(days=days)).strftime('%Y-%m-%d %H:%M')
        c.execute('UPDATE likes_orders SET balance_before = ?, balance_after = ?, raw = ?, upstream_id = ?, region = ?, '
                  'end_at = ?, days_remaining = ?, requested_by = ? WHERE id = ?',
                  (bal_before, money(bal_before - total), json.dumps(data, default=str), str(res.get('id') or ''),
                   'Auto (by UID)', end_at, days, u['name'], order_id))
        c.commit()
    LIKES_CACHE.clear()
    return jsonify({'ok': True, 'order_id': order_id})

@app.route('/api/likes/check-id')
def likes_check_id():
    u, err = need()
    if err:
        return err
    uid = str(request.args.get('uid') or '').strip()
    if not re.fullmatch(r'\d{7,15}', uid):
        return jsonify({'error': 'Player UID must be 7 to 15 digits.'}), 400
    data, perr = likes_request('/check-id', {'uid': uid})
    if perr:
        return jsonify({'error': perr}), 503
    if not (isinstance(data, dict) and data.get('success')):
        return jsonify({'error': str((data or {}).get('error') or 'Could not check this ID.')}), 400
    return jsonify({'info': data.get('data') or {}})

@app.route('/api/likes/uid-stats')
def likes_uid_stats():
    u, err = need()
    if err:
        return err
    uid = str(request.args.get('uid') or '').strip()
    if not re.fullmatch(r'\d{7,15}', uid):
        return jsonify({'error': 'Player UID must be 7 to 15 digits.'}), 400
    days = likes_int(request.args.get('days')) or 30
    days = max(1, min(30, days))
    data, perr = likes_request('/uid-stats', {'uid': uid, 'days': days})
    if perr:
        return jsonify({'error': perr}), 503
    if not (isinstance(data, dict) and data.get('success')):
        return jsonify({'error': str((data or {}).get('error') or 'Could not load history.')}), 400
    return jsonify({'stats': data.get('data') or {}})

@app.route('/api/likes/meta')
def likes_meta():
    u, err = need()
    if err:
        return err
    with tx() as c:
        rk = likes_role_key(c, u['name'], u['role'])
        servers = likes_server_list(c)
        prices = {pk: likes_price(c, rk, 'price', pk) for pk in ('100', '200')}
        sub_prices = {pk: likes_price(c, rk, 'sub_price', pk) for pk in ('100', '200')}
    return jsonify({'servers': servers, 'role': rk, 'prices': prices, 'sub_prices': sub_prices})

@app.route('/api/likes/cancel', methods=['POST'])
def likes_cancel():
    u, err = need()
    if err:
        return err
    wait = likes_rate_check(u['name'])
    if wait:
        return jsonify({'error': 'Please wait ' + str(wait) + ' seconds before the next request.'}), 429
    d_cancel = body()
    uid = str(d_cancel.get('uid') or '').strip()
    oid = str(d_cancel.get('order_id') or '').strip()
    if not uid and oid:
        with tx() as c:
            found = c.execute("SELECT uid FROM likes_orders WHERE id = ? AND kind = 'subscribe'", (oid,)).fetchone()
        if found:
            uid = found['uid']
    if not re.fullmatch(r'\d{7,15}', uid):
        return jsonify({'error': 'Player UID must be 7 to 15 digits.'}), 400
    with tx() as c:
        owned = c.execute("SELECT 1 FROM likes_orders WHERE uid = ? AND kind = 'subscribe' AND status = 'active' AND (user = ? OR ? = 'admin')",
                          (uid, u['name'], u['role'])).fetchone()
    if not owned:
        return jsonify({'error': 'No active subscription found for this UID.'}), 404
    data, perr = likes_request('/subscribe/cancel', {'uid': uid})
    if perr:
        return jsonify({'error': perr}), 503
    if not (isinstance(data, dict) and data.get('success')):
        return jsonify({'error': str((data or {}).get('error') or 'Could not cancel the subscription.')}), 400
    with tx() as c:
        c.execute("UPDATE likes_orders SET status = 'cancelled' WHERE uid = ? AND kind = 'subscribe' AND status = 'active'", (uid,))
        c.commit()
    LIKES_CACHE.clear()
    return jsonify({'ok': True})

@app.route('/api/likes/subscriptions')
def likes_subscriptions_detail():
    u, err = need()
    if err:
        return err
    with tx() as c:
        if u['role'] == 'admin':
            rows = c.execute("SELECT * FROM likes_orders WHERE kind = 'subscribe' AND status = 'active' ORDER BY created DESC").fetchall()
        else:
            rows = c.execute("SELECT * FROM likes_orders WHERE kind = 'subscribe' AND status = 'active' AND user = ? ORDER BY created DESC",
                             (u['name'],)).fetchall()
        ours = [likes_order_dict(r) for r in rows]
    upstream, perr = likes_cached('/subscriptions', {'active_only': 'true'})
    data = upstream.get('data') if isinstance(upstream, dict) else None
    if isinstance(data, dict):
        data = data.get('subscriptions') or data.get('items') or []
    if not isinstance(data, list):
        data = []
    by_uid = {}
    for it in data:
        if isinstance(it, dict):
            by_uid[str(it.get('target_uid') or it.get('uid') or '')] = it
    return jsonify({'subscriptions': [{'order': o, 'api': by_uid.get(o['uid'])} for o in ours],
                    'api_error': perr})

@app.route('/api/likes/receipt/<order_id>/pdf')
def likes_receipt_pdf(order_id):
    u, err = need()
    if err:
        return err
    with tx() as c:
        r = c.execute('SELECT * FROM likes_orders WHERE id = ?', (order_id,)).fetchone()
    if not r or (u['role'] != 'admin' and r['user'] != u['name']):
        return jsonify({'error': 'Order not found.'}), 404
    o = likes_order_dict(r)
    if o['kind'] == 'subscribe':
        service = 'Subscription: ' + str(o['pack']) + ' likes per day for ' + str(o['days']) + ' days'
    else:
        service = str(o['pack']) + ' likes'
    pdf = likes_receipt_pdf_bytes(o, request.host_url.rstrip('/'))
    return Response(pdf, mimetype='application/pdf',
                    headers={'Content-Disposition': 'attachment; filename="receipt-' + o['id'] + '.pdf"'})

@app.route('/api/likes/orders')
def likes_orders_list():
    u, err = need()
    if err:
        return err
    day = str(request.args.get('day') or '')
    with tx() as c:
        if u['role'] == 'admin':
            if day:
                rows = c.execute('SELECT * FROM likes_orders WHERE substr(created,1,10) = ? ORDER BY created DESC', (day,)).fetchall()
            else:
                rows = c.execute('SELECT * FROM likes_orders ORDER BY created DESC LIMIT 300').fetchall()
        else:
            rows = c.execute('SELECT * FROM likes_orders WHERE user = ? ORDER BY created DESC LIMIT 300', (u['name'],)).fetchall()
    return jsonify({'orders': [likes_order_dict(r) for r in rows]})

@app.route('/api/likes/order/<order_id>')
def likes_order_detail(order_id):
    u, err = need()
    if err:
        return err
    with tx() as c:
        r = c.execute('SELECT * FROM likes_orders WHERE id = ?', (order_id,)).fetchone()
    if not r or (u['role'] != 'admin' and r['user'] != u['name']):
        return jsonify({'error': 'Order not found.'}), 404
    o = likes_order_dict(r)
    raw = o.get('raw')
    try:
        o['raw'] = json.loads(raw) if raw else None
    except ValueError:
        pass
    return jsonify({'order': o})

@app.route('/api/likes/invoice/<order_id>')
def likes_invoice(order_id):
    u, err = need()
    if err:
        return err
    with tx() as c:
        r = c.execute('SELECT * FROM likes_orders WHERE id = ?', (order_id,)).fetchone()
    if not r or (u['role'] != 'admin' and r['user'] != u['name']):
        return jsonify({'error': 'Order not found.'}), 404
    o = likes_order_dict(r)
    if o['kind'] == 'subscribe':
        description = 'Subscription: ' + o['pack'] + ' likes per day for ' + str(o['days']) + ' days (daily at 04:00 BD time)'
    else:
        description = o['pack'] + ' likes'
    invoice = {
        'company': COMPANY_NAME,
        'website': request.host_url.rstrip('/'),
        'invoice_no': o['id'],
        'date': o['created'],
        'seller': o['user'],
        'seller_role': o['seller_role'],
        'server': o['server'],
        'uid': o['uid'],
        'nickname': o['nickname'],
        'description': description,
        'likes_before': o['likes_before'],
        'likes_after': o['likes_after'],
        'likes_given': o['likes_given'],
        'status': o['status'],
    }
    return jsonify({'invoice': invoice})

@app.route('/api/admin/likes')
def admin_likes():
    u, err = need('admin')
    if err:
        return err
    day = str(request.args.get('day') or '') or now_sl().strftime('%Y-%m-%d')
    with tx() as c:
        orders = [likes_order_dict(r) for r in c.execute(
            'SELECT * FROM likes_orders WHERE substr(created,1,10) = ? ORDER BY created DESC', (day,)).fetchall()]
        active = [likes_order_dict(r) for r in c.execute(
            "SELECT * FROM likes_orders WHERE kind = 'subscribe' AND status = 'active' ORDER BY created DESC").fetchall()]
        prices = {}
        for rk in ('customer', 'reseller', 'subreseller'):
            prices[rk] = {'price_100': money(likes_setting(c, 'likes_price_%s_100' % rk)),
                          'price_200': money(likes_setting(c, 'likes_price_%s_200' % rk)),
                          'sub_price_100': money(likes_setting(c, 'likes_sub_price_%s_100' % rk)),
                          'sub_price_200': money(likes_setting(c, 'likes_sub_price_%s_200' % rk))}
        servers = likes_server_list(c)
        active_count = len(active)
    totals = {'orders': sum(1 for o in orders if o['kind'] == 'likes'),
              'likes_given': sum((o['likes_given'] or 0) for o in orders if o['kind'] == 'likes'),
              'charged': money(sum((o['charged'] or 0) for o in orders))}
    members, mem_err = likes_cached('/subscriptions', {'active_only': 'true'})
    usage, usage_err = likes_cached('/status')
    return jsonify({'day': day, 'orders': orders, 'totals': totals, 'active_subscriptions': active,
                    'prices': prices, 'servers': servers, 'active_count': active_count,
                    'api_members': (members or {}).get('data') if isinstance(members, dict) else None,
                    'api_members_error': mem_err,
                    'api_status': usage if isinstance(usage, dict) and usage.get('success') else None,
                    'api_status_error': usage_err})

@app.route('/api/admin/likes/prices', methods=['POST'])
def admin_likes_prices():
    u, err = need('admin')
    if err:
        return err
    d = body()
    roles = d.get('roles') if isinstance(d.get('roles'), dict) else {}
    try:
        for rk in ('customer', 'reseller', 'subreseller'):
            row = roles.get(rk) or {}
            pairs = {'price_100': 'price_%s_100' % rk, 'price_200': 'price_%s_200' % rk,
                     'sub_price_100': 'sub_price_%s_100' % rk, 'sub_price_200': 'sub_price_%s_200' % rk}
            for field, key in pairs.items():
                value = money(row.get(field) or 0)
                if value < 0:
                    return jsonify({'error': 'Prices cannot be negative.'}), 400
                set_setting('likes_' + key, value)
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter valid prices.'}), 400
    return jsonify({'ok': True})

COMPANY_NAME = ''

def _inv_unwrap(x):
    if not isinstance(x, dict):
        return {}
    inner = x.get('data')
    return inner if isinstance(inner, dict) else x

def _inv_pick(d, keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ''):
            return d[k]
    return None

@app.route('/api/ffglory/invoice/<group_id>')
def ffglory_invoice(group_id):
    u, err = need()
    if err:
        return err
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', group_id):
        return jsonify({'error': 'Invalid group id.'}), 400
    with tx() as c:
        order = c.execute('SELECT * FROM ffglory_orders WHERE group_id = ?', (group_id,)).fetchone()
        if not order or (u['role'] != 'admin' and order['user'] != u['name']):
            return jsonify({'error': 'Group not found.'}), 404
        me = c.execute('SELECT parent FROM users WHERE name = ?', (u['name'],)).fetchone()
    out = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = {
            'glory': ex.submit(ffglory_request, 'POST', '/api/client/group-action', {'action': 'get-glory', 'group_id': group_id}),
            'clan': ex.submit(ffglory_request, 'POST', '/api/client/group-action', {'action': 'get-clan-info', 'group_id': group_id}),
        }
        for key, fut in futs.items():
            try:
                out[key] = fut.result(timeout=FFGLORY_HTTP_TIMEOUT + 2)
            except Exception:
                out[key] = {}
    glory = _inv_unwrap(out['glory'])
    clan = _inv_unwrap(out['clan'])
    bots = _inv_pick(glory, ['accounts', 'account_count', 'accounts_count', 'bots', 'bot_count'])
    if isinstance(bots, list):
        bots = len(bots)
    try:
        bots = int(bots)
    except (TypeError, ValueError):
        bots = 4  # one launch = 4 bots, as configured for this shop
    if me and me['parent']:
        seller_role = 'Sub-reseller'
    elif u['role'] == 'admin':
        seller_role = 'Admin'
    else:
        seller_role = 'Reseller'
    import hashlib
    invoice = {
        'company': COMPANY_NAME,
        'website': request.host_url.rstrip('/'),
        'invoice_no': 'SX-' + hashlib.sha256(group_id.encode()).hexdigest()[:8].upper(),
        'date': sl_stamp(),
        'seller': u['name'],
        'seller_role': seller_role,
        'guild_name': _inv_pick(clan, ['clan_name', 'guild_name', 'clanName', 'name']) or '',
        'guild_id': order['clan_id'],
        'guild_level': _inv_pick(clan, ['level', 'clan_level', 'guild_level']),
        'server': _inv_pick(clan, ['server', 'server_name']) or order['region_name'],
        'bots': bots,
        'launched_at': order['created'],
        'group_id': group_id,
        'status': order['status'],
    }
    return jsonify({'invoice': invoice})

@app.route('/api/ffglory/store/activity')
def ffglory_store_activity():
    u,err=need()
    if err:return err
    with tx() as c:
        if u['role']=='admin':
            rows=c.execute('SELECT created,user,actor,role,group_id,action,detail FROM ffglory_activity ORDER BY id DESC LIMIT 300').fetchall()
        else:
            rows=c.execute('SELECT created,user,actor,role,group_id,action,detail FROM ffglory_activity WHERE user=? ORDER BY id DESC LIMIT 200',(u['name'],)).fetchall()
    return jsonify({'activity':[dict(r) for r in rows]})

@app.route('/api/ffglory/store/group-action',methods=['POST'])
def ffglory_store_group_action():
    u,err=need()
    if err:return err
    d=body();gid=str(d.get('group_id') or '').strip();action=str(d.get('action') or '').strip()
    if action not in ('restart','stop','get-glory','get-clan-info') or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',gid):return jsonify({'error':'Invalid action.'}),400
    with tx() as c:owned=c.execute('SELECT 1 FROM ffglory_orders WHERE group_id=? AND user=?',(gid,u['name'])).fetchone()
    if not owned:return jsonify({'error':'You can only manage your own Glory groups.'}),403
    try:
        result=ffglory_request('POST','/api/client/group-action',{'action':action,'group_id':gid})
        with tx() as c:
            if action in ('restart','stop','delete'):
                status={'restart':'running','stop':'stopped','delete':'deleted'}[action]
                c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=? AND user=?',(status,gid,u['name']))
            log_ffglory_activity(c,u['name'],u['name'],u['role'],gid,action,'Reseller group action')
            c.commit()
        return jsonify(result)
    except (RuntimeError,ValueError) as exc:return jsonify({'error':str(exc)}),502

@app.route('/api/ffglory/overview')
def ffglory_overview():
    u, err = need('admin')
    if err:
        return err
    if not os.environ.get('FFGLORY_API_KEY', '').strip():
        return jsonify({'error': 'FFGlory API key is not set. Add FFGLORY_API_KEY in your hosting environment and restart the app.'}), 503

    # Run read-only requests concurrently so a slow endpoint does not multiply the wait time.
    calls = {
        'account': ('GET', '/api/auth/me'),
        'pricing': ('GET', '/api/pricing'),
        'groups': ('GET', '/api/client/my-groups'),
        'coupons': ('GET', '/api/client/my-coupons')
    }
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {name: executor.submit(ffglory_request, method, endpoint)
                       for name, (method, endpoint) in calls.items()}
            result = {name: future.result(timeout=FFGLORY_HTTP_TIMEOUT + 2)
                      for name, future in futures.items()}
        # Validate response shapes before the front-end consumes them.
        if not isinstance(result['account'], dict) or not isinstance(result['pricing'], dict):
            raise RuntimeError('FFGlory returned an unexpected account or pricing response.')
        if not isinstance(result['groups'], list) or not isinstance(result['coupons'], list):
            raise RuntimeError('FFGlory returned an unexpected groups or coupons response.')
        # Synchronize locally purchased reseller groups with the upstream List My Groups response.
        remote = {str(g.get('group_id')): g for g in result['groups'] if isinstance(g,dict) and g.get('group_id')}
        with tx() as c:
            for gid, g in remote.items():
                upstream_status = str(g.get('status') or 'unknown')[:40]
                c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=?', (upstream_status,gid))
            remote_ids = set(remote)
            for local in c.execute('SELECT group_id,status FROM ffglory_orders').fetchall():
                if local['group_id'] not in remote_ids and local['status'] not in ('deleted','stopped'):
                    c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=?', ('offline',local['group_id']))
            result['resellerOrders'] = [dict(r) for r in c.execute('SELECT * FROM ffglory_orders ORDER BY created DESC LIMIT 500')]
            result['activity'] = [dict(r) for r in c.execute('SELECT created,user,actor,role,group_id,action,detail FROM ffglory_activity ORDER BY id DESC LIMIT 500')]
            c.commit()
        return jsonify(result)
    except (RuntimeError, ValueError, TimeoutError) as exc:
        return jsonify({'error': str(exc)}), 502


@app.route('/api/ffglory/group-details', methods=['POST'])
def ffglory_group_details():
    u, err = need('admin')
    if err:
        return err
    group_id = str(body().get('group_id') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', group_id):
        return jsonify({'error': 'Invalid group id.'}), 400
    out = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = {
            'glory': ex.submit(ffglory_request, 'POST', '/api/client/group-action', {'action': 'get-glory', 'group_id': group_id}),
            'clan': ex.submit(ffglory_request, 'POST', '/api/client/group-action', {'action': 'get-clan-info', 'group_id': group_id}),
        }
        for key, fut in futs.items():
            try:
                out[key] = fut.result(timeout=FFGLORY_HTTP_TIMEOUT + 2)
            except Exception as exc:
                out[key] = {'error': str(exc)[:200]}
    return jsonify(out)

@app.route('/api/ffglory/groups', methods=['POST'])
def ffglory_launch_group():
    u, err = need('admin')
    if err:
        return err
    d = body()
    region = str(d.get('region') or '').strip()
    clan_id = str(d.get('clan_id') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', region) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', clan_id):
        return jsonify({'error': 'Enter a valid region and clan ID.'}), 400
    try:
        return jsonify(ffglory_request('POST', '/api/client/auto-clan-group',
                                       {'region': region, 'clan_id': clan_id}))
    except (RuntimeError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 502


@app.route('/api/ffglory/group-action', methods=['POST'])
def ffglory_group_action():
    u, err = need('admin')
    if err:
        return err
    d = body()
    action = str(d.get('action') or '').strip()
    group_id = str(d.get('group_id') or '').strip()
    if action not in ('restart', 'stop', 'delete', 'get-glory', 'get-clan-info') or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', group_id):
        return jsonify({'error': 'Invalid group action.'}), 400
    try:
        result = ffglory_request('POST', '/api/client/group-action', {'action': action, 'group_id': group_id})
        with tx() as c:
            if action in ('restart','stop','delete'):
                status = {'restart':'running','stop':'stopped','delete':'deleted'}[action]
                c.execute('UPDATE ffglory_orders SET status=? WHERE group_id=?', (status,group_id))
            owner_row = c.execute('SELECT user FROM ffglory_orders WHERE group_id=? LIMIT 1', (group_id,)).fetchone()
            owner = owner_row['user'] if owner_row else 'admin'
            log_ffglory_activity(c,owner,u['name'],u['role'],group_id,action,'Admin group action')
            c.commit()
        return jsonify(result)
    except (RuntimeError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 502


@app.route('/api/ffglory/coupons', methods=['POST'])
def ffglory_create_coupon():
    u, err = need('admin')
    if err:
        return err
    d = body()
    try:
        basic = int(d.get('basic_credits', 0))
        premium = int(d.get('premium_credits', 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Credit amounts must be whole numbers.'}), 400
    if basic < 0 or basic > 100 or premium < 0 or premium > 20 or basic + premium < 1:
        return jsonify({'error': 'Basic credits must be 0–100 and premium credits 0–20; at least one is required.'}), 400
    try:
        return jsonify(ffglory_request('POST', '/api/client/create-coupon',
                                       {'basic_credits': basic, 'premium_credits': premium}))
    except (RuntimeError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 502


@app.route('/api/ffglory/coupon-action', methods=['POST'])
def ffglory_cancel_coupon():
    u, err = need('admin')
    if err:
        return err
    code = str(body().get('code') or '').strip().upper()
    if not re.fullmatch(r'[A-Z0-9-]{3,40}', code):
        return jsonify({'error': 'Enter a valid coupon code.'}), 400
    try:
        return jsonify(ffglory_request('POST', '/api/client/cancel-coupon', {'code': code}))
    except (RuntimeError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 502

@app.route('/')
def index():
    html = INDEX_HTML
    if html is None:
        with open(os.path.join(BASE, 'index.html'), encoding='utf-8') as f:
            html = f.read()
    return Response(html, mimetype='text/html')

@app.route('/api/login', methods=['POST'])
def login():
    d = body()
    name = (d.get('name') or '').strip()
    pw = d.get('pass') or ''
    with tx() as c:
        u = c.execute('SELECT * FROM users WHERE lower(name) = lower(?)', (name,)).fetchone()
        if not u or not check_password_hash(u['pass'], pw):
            log_activity(name[:60] or '?', '', 'failed_login', 'Wrong username or password')
            discord_send('online', '🔴 Failed login attempt',
                         [('👤 Username tried', name[:60] or '(empty)'), ('⚠️ Result', 'Wrong username or password')], 'red')
            return jsonify({'error': 'Incorrect username or password.'}), 401
        token = secrets.token_urlsafe(24)
        c.execute('INSERT INTO sessions VALUES(?,?,?)', (token, u['name'], int(time.time())))
        c.commit()
    LAST_SEEN[u['name']] = time.time()
    log_activity(u['name'], u['role'], 'login', 'Signed in')
    discord_send('online', '🟢 ' + u['name'] + ' is online',
                 [('👤 User', u['name']), ('🎭 Role', u['role'].title()), ('📍 Status', 'Just logged in and is using the site')], 'green')
    return jsonify({'token': token, 'name': u['name'], 'role': u['role'], 'expiresIn': SESSION_SECONDS})

USERNAME_RE = re.compile(r'[A-Za-z0-9_.-]{3,30}')
EMAIL_RE = re.compile(r'[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}')
RENAME_TARGETS = [('sessions', 'name'), ('prices', 'reseller'), ('assigned', 'owner'),
                  ('transactions', 'user'), ('transactions', 'by'), ('topup_requests', 'user'),
                  ('support_tickets', 'user'), ('support_messages', 'sender'), ('vps_orders', 'user'),
                  ('ffglory_orders', 'user'), ('notifications', 'user'), ('ffglory_activity', 'user'),
                  ('ffglory_activity', 'actor'), ('users', 'name')]

def rename_user(c, old, new):
    for table, col in RENAME_TARGETS:
        try:
            c.execute('UPDATE ' + table + ' SET ' + col + ' = ? WHERE ' + col + ' = ?', (new, old))
        except sqlite3.OperationalError:
            pass
    c.execute('UPDATE users SET parent = ? WHERE parent = ?', (new, old))

@app.route('/api/register', methods=['POST'])
def register():
    d = body()
    name = (d.get('name') or '').strip()
    email = (d.get('email') or '').strip().lower()
    pw = d.get('pass') or ''
    if not USERNAME_RE.fullmatch(name):
        return jsonify({'error': 'Username: 3-30 characters (letters, numbers, _ . -).'}), 400
    if not EMAIL_RE.fullmatch(email) or len(email) > 120:
        return jsonify({'error': 'Enter a valid email address.'}), 400
    if len(pw) < 6 or len(pw) > 64:
        return jsonify({'error': 'Password must be 6-64 characters.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'That username is taken.'}), 400
        if c.execute('SELECT 1 FROM users WHERE lower(email) = ?', (email,)).fetchone():
            return jsonify({'error': 'That email is already registered.'}), 400
        c.execute('INSERT INTO users(name, pass, role, coins, plain, email) VALUES(?,?,?,?,?,?)',
                  (name, generate_password_hash(pw), 'customer', 0, '', email))
        c.commit()
    log_activity(name, 'customer', 'register', 'Created a customer account')
    discord_send('online', '🆕 New customer registered', [('👤 User', name), ('📧 Email', email)], 'blue')
    return jsonify({'ok': True})

@app.route('/api/profile', methods=['POST'])
def update_profile():
    u, err = need()
    if err:
        return err
    d = body()
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if not check_password_hash(me['pass'], d.get('currentPass') or ''):
            return jsonify({'error': 'Enter your current password to save changes.'}), 400
        new_name = (d.get('newName') or '').strip() or me['name']
        if new_name != me['name']:
            if not USERNAME_RE.fullmatch(new_name):
                return jsonify({'error': 'Username: 3-30 characters (letters, numbers, _ . -).'}), 400
            if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?) AND name <> ?', (new_name, me['name'])).fetchone():
                return jsonify({'error': 'That username is taken.'}), 400
        email = (d.get('email') or '').strip().lower()
        if email != (me['email'] or ''):
            if email and (not EMAIL_RE.fullmatch(email) or len(email) > 120):
                return jsonify({'error': 'Enter a valid email address.'}), 400
            if email and c.execute('SELECT 1 FROM users WHERE lower(email) = ? AND name <> ?', (email, me['name'])).fetchone():
                return jsonify({'error': 'That email is already used by another account.'}), 400
        new_pass = d.get('newPass') or ''
        if new_pass and (len(new_pass) < 6 or len(new_pass) > 64):
            return jsonify({'error': 'New password must be 6-64 characters.'}), 400
        avatar = me['avatar'] or ''
        if d.get('avatar') is not None:
            pic = str(d.get('avatar'))
            if pic == '':
                avatar = ''
            elif pic.startswith('data:image/') and len(pic) <= 300000:
                avatar = pic
            else:
                return jsonify({'error': 'Profile picture must be an image under 200 KB.'}), 400
        pw_hash = generate_password_hash(new_pass) if new_pass else me['pass']
        plain = me['plain'] or ''
        if new_pass:
            plain = new_pass if me['role'] == 'reseller' else ''
        if new_name != me['name']:
            rename_user(c, me['name'], new_name)
        c.execute('UPDATE users SET pass = ?, plain = ?, email = ?, avatar = ? WHERE name = ?',
                  (pw_hash, plain, email, avatar, new_name))
        c.commit()
    return jsonify({'ok': True, 'name': new_name})

@app.route('/api/admin/role', methods=['POST'])
def change_role():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = str(d.get('name') or '').strip()
    role = str(d.get('role') or '')
    if role not in ('customer', 'reseller'):
        return jsonify({'error': 'Choose customer or reseller.'}), 400
    with tx() as c:
        target = c.execute('SELECT role FROM users WHERE name = ?', (name,)).fetchone()
        if not target or target['role'] not in ('customer', 'reseller'):
            return jsonify({'error': 'Only customer and reseller accounts can change role.'}), 400
        c.execute('UPDATE users SET role = ? WHERE name = ?', (role, name))
        c.execute('DELETE FROM sessions WHERE name = ?', (name,))
        c.commit()
    log_activity(u['name'], u['role'], 'role', name + ' changed to ' + role)
    discord_send('online', '🎭 Role changed', [('👤 User', name), ('🎭 New role', role.title()), ('🛡️ By', u['name'])], 'amber')
    return jsonify({'ok': True})

SPEND_KINDS = ('purchase', 'vps', 'ffglory')

@app.route('/api/my/analytics')
def my_analytics():
    u, err = need()
    if err:
        return err
    now = now_sl()
    days = [(now - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(6, -1, -1)]
    with tx() as c:
        me = c.execute('SELECT role, coins FROM users WHERE name = ?', (u['name'],)).fetchone()
        rows = [dict(r) for r in c.execute(
            'SELECT time, kind, amount, product, duration, qty, note, balance FROM transactions '
            'WHERE user = ? ORDER BY time DESC LIMIT 500', (u['name'],))]
        tops = [dict(r) for r in c.execute(
            'SELECT created AS time, amount, method, status, admin_note FROM topup_requests '
            'WHERE user = ? ORDER BY created DESC LIMIT 200', (u['name'],))]
    daily = {d: 0.0 for d in days}
    spent_total = topups_total = refunds_total = 0.0
    orders_week = 0
    activity = []
    for r in rows:
        k = r['kind']; amt = float(r['amount'] or 0); day = (r['time'] or '')[:10]
        if k in SPEND_KINDS and amt < 0:
            spent_total += -amt
            if day in daily:
                daily[day] += -amt
                orders_week += 1
            group, title = 'spend', (r['product'] or 'Purchase') + (' · ' + r['duration'] if r['duration'] else '')
        elif k == 'refund':
            refunds_total += amt; group, title = 'refund', 'Refund' + (' · ' + (r['product'] or '') if r['product'] else '')
        elif k == 'topup':
            topups_total += amt; group, title = 'topup', 'Balance added' + (' · ' + r['note'] if r['note'] else '')
        elif k == 'deduct':
            group, title = 'other', 'Balance removed' + (' · ' + r['note'] if r['note'] else '')
        else:
            group, title = 'other', (r['product'] or k.title())
        activity.append({'time': r['time'], 'title': title, 'amount': amt, 'group': group, 'status': 'done'})
    pending = 0
    for t in tops:
        amt = float(t['amount'] or 0)
        if t['status'] == 'pending':
            pending += 1
        activity.append({'time': t['time'], 'title': 'Top-up request' + (' · ' + t['method'] if t['method'] else ''),
                         'amount': amt, 'group': 'topup', 'status': t['status'] or 'pending'})
    activity.sort(key=lambda a: a['time'] or '', reverse=True)
    return jsonify({
        'role': me['role'], 'balance': float(me['coins'] or 0),
        'spent_week': round(sum(daily.values()), 2), 'orders_week': orders_week,
        'spent_total': round(spent_total, 2), 'topups_total': round(topups_total, 2),
        'refunds_total': round(refunds_total, 2), 'pending_topups': pending,
        'days': [{'date': d, 'spent': round(daily[d], 2)} for d in days],
        'activity': activity[:300],
    })

@app.route('/api/logout', methods=['POST'])
def logout():
    who = current_user()
    with tx() as c:
        c.execute('DELETE FROM sessions WHERE token = ?', (request.headers.get('X-Token', ''),))
        c.commit()
    if who:
        LAST_SEEN.pop(who['name'], None)
        log_activity(who['name'], who['role'], 'logout', 'Signed out')
        discord_send('online', '⚪ ' + who['name'] + ' went offline',
                     [('👤 User', who['name']), ('🎭 Role', who['role'].title()), ('📍 Status', 'Logged out')], 'grey')
    return jsonify({'ok': True})

@app.route('/api/ping', methods=['POST'])
def ping():
    u, err = need()
    if err:
        return err
    touch_presence(u['name'], u['role'])
    with tx() as c:
        m = is_maintenance(c)
    return jsonify({'ok': True, 'maintenance': m})

def init_vps():
    with tx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS vps_plans(id TEXT PRIMARY KEY, name TEXT, base_gb INTEGER, price_rs REAL, extra_gb_rs REAL,
            cpu TEXT, ram TEXT, disk TEXT, bandwidth TEXT, pos INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS vps_orders(id TEXT PRIMARY KEY, user TEXT, plan_id TEXT, plan_name TEXT, vps_user TEXT,
            vps_pass TEXT, months INTEGER, gb INTEGER, total REAL, status TEXT, created TEXT, starts INTEGER DEFAULT 0,
            expires INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, user TEXT, message TEXT, created TEXT, read INTEGER DEFAULT 0);
        """)

def _vps_alter():
    with tx() as c:
        for col in ('slots INTEGER DEFAULT 0', 'ram_mb INTEGER DEFAULT 0'):
            try:
                c.execute('ALTER TABLE vps_orders ADD COLUMN ' + col)
            except Exception:
                pass
        c.commit()

init_vps()
_vps_alter()

DEFAULT_VPS_CFG = {'slots': [1, 2, 3, 5, 10],
                   'ram': [{'id': 'r512', 'label': '512 MB', 'mb': 512, 'price': 200},
                           {'id': 'r1g', 'label': '1 GB', 'mb': 1024, 'price': 350}]}

def vps_config(c):
    row = c.execute("SELECT value FROM settings WHERE key = 'vps_config'").fetchone()
    cfg = None
    if row and row['value']:
        try:
            cfg = json.loads(row['value'])
        except Exception:
            cfg = None
    if cfg is None:
        cfg = json.loads(json.dumps(DEFAULT_VPS_CFG))
    for t in cfg.get('ram', []):
        t.setdefault('customer_price', t.get('price', 0))
    return cfg

@app.route('/api/vps/config', methods=['POST'])
def save_vps_config():
    u, err = need('admin')
    if err:
        return err
    d = body()
    try:
        slots = sorted({int(x) for x in (d.get('slots') or []) if 1 <= int(x) <= 50})
    except (TypeError, ValueError):
        return jsonify({'error': 'Slot counts must be whole numbers.'}), 400
    if not slots:
        return jsonify({'error': 'Add at least one slot option.'}), 400
    ram = []
    for t in (d.get('ram') or [])[:10]:
        if not isinstance(t, dict):
            return jsonify({'error': 'Check the RAM tiers.'}), 400
        try:
            mb = int(float(t.get('mb')))
            price = float(t.get('price'))
            cprice = float(t.get('customer_price', price))
        except (TypeError, ValueError):
            return jsonify({'error': 'Each RAM tier needs a size and price.'}), 400
        label = str(t.get('label') or '').strip()[:20]
        if not label or not 128 <= mb <= 65536 or price < 0 or cprice < 0:
            return jsonify({'error': 'Check each RAM tier size and price.'}), 400
        ram.append({'id': str(t.get('id') or '') or uuid.uuid4().hex[:8], 'label': label, 'mb': mb, 'price': price, 'customer_price': cprice})
    if not ram:
        return jsonify({'error': 'Add at least one RAM tier.'}), 400
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('vps_config', ?)",
                  (json.dumps({'slots': slots, 'ram': ram}),))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/plans', methods=['POST'])
def save_vps_plan():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = str(d.get('name') or '').strip()[:60]
    try:
        base_gb = int(d.get('base_gb'))
        price = float(d.get('price_rs'))
        extra = float(d.get('extra_gb_rs') or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter valid numbers for GB and price.'}), 400
    if not name or base_gb < 1 or price < 0 or extra < 0:
        return jsonify({'error': 'Plan name, GB and price are required.'}), 400
    pid = str(d.get('id') or '').strip() or uuid.uuid4().hex
    with tx() as c:
        pos = c.execute('SELECT COALESCE(MAX(pos), 0) + 1 FROM vps_plans').fetchone()[0]
        c.execute('INSERT INTO vps_plans VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                  'name=excluded.name, base_gb=excluded.base_gb, price_rs=excluded.price_rs, extra_gb_rs=excluded.extra_gb_rs, '
                  'cpu=excluded.cpu, ram=excluded.ram, disk=excluded.disk, bandwidth=excluded.bandwidth',
                  (pid, name, base_gb, price, extra, str(d.get('cpu') or '')[:40], str(d.get('ram') or '')[:40],
                   str(d.get('disk') or '')[:40], str(d.get('bandwidth') or '')[:40], pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/plans/<path:pid>', methods=['DELETE'])
def delete_vps_plan(pid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        c.execute('DELETE FROM vps_plans WHERE id = ?', (pid,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/order', methods=['POST'])
def vps_order():
    u, err = need()
    if err:
        return err
    d = body()
    username = str(d.get('username') or '').strip()
    password = str(d.get('password') or '')
    if not re.fullmatch(r'[a-z0-9_-]{3,24}', username):
        return jsonify({'error': 'Username: 3-24 characters, lowercase letters, numbers, _ or -.'}), 400
    if len(password) < 6 or len(password) > 64:
        return jsonify({'error': 'Password must be 6-64 characters.'}), 400
    try:
        slots = int(d.get('slots'))
        months = int(d.get('months'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Choose app slots and months.'}), 400
    if not 1 <= months <= 12:
        return jsonify({'error': 'Months must be 1 to 12.'}), 400
    with tx() as c:
        cfg = vps_config(c)
        if slots not in cfg['slots']:
            return jsonify({'error': 'Choose a valid number of app slots.'}), 400
        tier = next((t for t in cfg['ram'] if t['id'] == str(d.get('ram_id') or '')), None)
        if not tier:
            return jsonify({'error': 'Choose a RAM tier.'}), 400
        unit_price = float(tier.get('customer_price', tier['price'])) if u['role'] == 'customer' else float(tier['price'])
        total = money(slots * unit_price * months / USD_LKR_RATE)
        me = c.execute('SELECT coins FROM users WHERE name = ?', (u['name'],)).fetchone()
        if money(me['coins']) < total:
            return jsonify({'error': 'Insufficient balance. Required: ' + lkr(total), 'required': total}), 400
        oid = uuid.uuid4().hex
        plan_name = f"{slots} app slot(s) \u00b7 {tier['label']}"
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (total, u['name']))
        record_tx(c, u['name'], 'vps', -total, u['name'], plan_name, f'{months} month(s)', 1, username)
        c.execute('INSERT INTO vps_orders(id,user,plan_id,plan_name,vps_user,vps_pass,months,gb,total,status,created,starts,expires,slots,ram_mb) '
                  'VALUES(?,?,?,?,?,?,?,?,?,?,?,0,0,?,?)',
                  (oid, u['name'], tier['id'], plan_name, username, password, months, 0, total, 'pending', sl_stamp(), slots, tier['mb']))
        c.commit()
    return jsonify({'ok': True, 'id': oid, 'total': total})

@app.route('/api/vps/orders/<path:oid>/approve', methods=['POST'])
def vps_approve(oid):
    u, err = need('admin')
    if err:
        return err
    d = body()
    with tx() as c:
        o = c.execute('SELECT * FROM vps_orders WHERE id = ?', (oid,)).fetchone()
        if not o:
            return jsonify({'error': 'Order not found.'}), 404
        if o['status'] != 'pending':
            return jsonify({'error': 'This order is not pending.'}), 400
        try:
            months = max(1, min(60, int(d.get('months') or o['months'])))
        except (TypeError, ValueError):
            months = o['months']
        start = int(time.time())
        expires = start + months * 30 * 86400
        c.execute("UPDATE vps_orders SET status = 'active', starts = ?, expires = ?, months = ? WHERE id = ?",
                  (start, expires, months, oid))
        c.execute('INSERT INTO notifications VALUES(?,?,?,?,0)',
                  (uuid.uuid4().hex, o['user'], f"Your {o['plan_name']} VPS is active. Open the VPS page to log in to your VPS panel.", sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/orders/<path:oid>/reject', methods=['POST'])
def vps_reject(oid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        o = c.execute('SELECT * FROM vps_orders WHERE id = ?', (oid,)).fetchone()
        if not o:
            return jsonify({'error': 'Order not found.'}), 404
        if o['status'] != 'pending':
            return jsonify({'error': 'Only pending orders can be rejected.'}), 400
        c.execute("UPDATE vps_orders SET status = 'rejected' WHERE id = ?", (oid,))
        c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (o['total'], o['user']))
        record_tx(c, o['user'], 'refund', o['total'], 'admin', o['plan_name'], f"{o['months']} month(s)", 1, 'VPS order rejected')
        c.execute('INSERT INTO notifications VALUES(?,?,?,?,0)',
                  (uuid.uuid4().hex, o['user'], f"Your {o['plan_name']} VPS order was rejected and refunded to your balance.", sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

THEME_VARS_PY = ['--bg', '--panel', '--line', '--txt', '--mut', '--acc', '--acc2', '--red', '--ok']

@app.route('/api/theme', methods=['GET'])
def get_theme():
    with tx() as c:
        row = c.execute("SELECT value FROM settings WHERE key = 'theme'").fetchone()
    try:
        colors = json.loads(row['value']) if row and row['value'] else {}
    except Exception:
        colors = {}
    return jsonify({'colors': {k: v for k, v in colors.items() if k in THEME_VARS_PY}})

@app.route('/api/theme', methods=['POST'])
def save_theme():
    u, err = need('admin')
    if err:
        return err
    colors = body().get('colors') or {}
    clean = {}
    for k, v in colors.items():
        if k not in THEME_VARS_PY or not re.fullmatch(r'#[0-9a-fA-F]{6}', str(v)):
            return jsonify({'error': 'Invalid colour value.'}), 400
        clean[k] = str(v).lower()
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('theme', ?)", (json.dumps(clean),))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/settings', methods=['POST'])
def save_vps_settings():
    u, err = need('admin')
    if err:
        return err
    url = str(body().get('panel_url') or '').strip()
    if url and not re.match(r'^https?://', url):
        return jsonify({'error': 'Link must start with https://'}), 400
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('vps_panel_url', ?)", (url,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/notifications/read', methods=['POST'])
def read_notifications():
    u, err = need()
    if err:
        return err
    with tx() as c:
        c.execute('UPDATE notifications SET read = 1 WHERE user = ?', (u['name'],))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/state')
def state():
    u, err = need()
    if err:
        return err
    touch_presence(u['name'], u['role'])
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        products, details = catalog(c)
        out = {'name': me['name'], 'role': me['role'], 'sub': bool(me['parent']), 'balance': money(me['coins']),
               'productPrices': [dict(r) for r in c.execute('SELECT product, duration, price FROM product_prices')],
               'products': products,
               'durations': [d['label'] for d in details], 'durationDetails': details, 'units': UNITS,
               'prices': price_map(c, me['name']),
               'myKeys': [dict(r) for r in c.execute(
                   'SELECT product, duration, key, owner, date FROM assigned WHERE owner = ? ORDER BY rowid DESC',
                   (me['name'],))],
               'myTransactions': [dict(r) for r in c.execute(
                   'SELECT * FROM transactions WHERE user = ? ORDER BY rowid DESC LIMIT 200', (me['name'],))]}
        subs = {}
        for r in c.execute('SELECT product, duration FROM product_prices'):
            subs.setdefault(r['product'], []).append(r['duration'])
        out['productSubs'] = subs
        out['maintenance'] = is_maintenance(c)
        out['perms'] = fin_perms(c)
        c.execute("UPDATE vps_orders SET status = 'expired' WHERE status = 'active' AND expires < ?", (int(time.time()),))
        c.commit()
        out['vpsPlans'] = [dict(r) for r in c.execute('SELECT * FROM vps_plans ORDER BY pos, name')]
        vq = 'SELECT id, user, plan_id, plan_name, vps_user, vps_pass, months, gb, total, status, created, starts, expires, slots, ram_mb FROM vps_orders '
        if me['role'] == 'admin':
            out['vpsOrders'] = [dict(r) for r in c.execute(vq + 'ORDER BY created DESC LIMIT 300')]
        else:
            out['vpsOrders'] = [dict(r) for r in c.execute(vq + 'WHERE user = ? ORDER BY created DESC', (me['name'],))]
        row = c.execute("SELECT value FROM settings WHERE key = 'vps_panel_url'").fetchone()
        out['vpsPanelUrl'] = row['value'] if row else ''
        vcfg = vps_config(c)
        if me['role'] == 'customer':
            for t in vcfg['ram']:
                t['price'] = t.get('customer_price', t['price'])
        out['vpsConfig'] = vcfg
        out['email'] = me['email'] or ''
        out['avatar'] = me['avatar'] or ''
        out['notifications'] = [dict(r) for r in c.execute(
            'SELECT id, message FROM notifications WHERE user = ? AND read = 0 ORDER BY created', (me['name'],))]
        cfg = {r['key']: r['value'] for r in c.execute("SELECT key,value FROM settings WHERE key IN ('payment_instructions','support_email')")}
        out['settings'] = {'paymentInstructions': cfg.get('payment_instructions',''), 'supportEmail': cfg.get('support_email','')}
        out['topups'] = [dict(r) for r in c.execute(
            'SELECT id,user,amount,method,reference,status,created,reviewed_by,reviewed_at,admin_note FROM topup_requests ' +
            ('' if me['role'] == 'admin' else 'WHERE user = ? ') + 'ORDER BY rowid DESC LIMIT 100',
            (() if me['role'] == 'admin' else (me['name'],)))]
        out['downloads'] = [dict(r) for r in c.execute(
            'SELECT id,title,product,url,file_name,created,COALESCE(tier,0) AS tier,CASE WHEN file_data IS NULL THEN 0 ELSE 1 END AS has_file FROM downloads ORDER BY rowid DESC')]
        out['unlock'] = unlock_state(c, me['name'])
        for d in out['downloads']:
            d['locked'] = bool(me['role'] != 'admin' and (out['unlock']['account_locked'] or d['tier'] > out['unlock']['level']))
            if d['locked']:
                d['url'] = ''
                d['has_file'] = 0
        tickets = c.execute('SELECT * FROM support_tickets ' + ('' if me['role'] == 'admin' else 'WHERE user = ? ') + 'ORDER BY updated DESC LIMIT 100',
                            (() if me['role'] == 'admin' else (me['name'],))).fetchall()
        out['supportTickets'] = []
        for ticket in tickets:
            item = dict(ticket)
            item['messages'] = [dict(m) for m in c.execute('SELECT sender,role,message,created FROM support_messages WHERE ticket_id=? ORDER BY rowid', (ticket['id'],))]
            out['supportTickets'].append(item)
        if me['role'] in ('admin', 'financial'):
            out['discord'] = {}
            for k, key in HOOK_KEYS.items():
                row = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
                out['discord'][k] = (row['value'] if row else '') or ''
            out['admins'] = [{'name': r['name'], 'role': r['role']} for r in c.execute("SELECT name, role FROM users WHERE role IN ('admin','financial') ORDER BY rowid")]
            out['roleUsers'] = [dict(r) for r in c.execute(
                "SELECT name, role FROM users WHERE role IN ('customer','reseller') ORDER BY lower(name)")]
            out['allKeys'] = [dict(r) for r in c.execute(
                'SELECT product, duration, key, owner, date FROM assigned ORDER BY rowid DESC')]
            out['transactions'] = [dict(r) for r in c.execute(
                'SELECT * FROM transactions ORDER BY rowid DESC LIMIT 1000')]
            out['inventory'] = [dict(r) for r in c.execute(
                'SELECT product, duration, COUNT(*) AS count FROM inventory GROUP BY product, duration')]
            out['inventoryTotal'] = c.execute('SELECT COUNT(*) n FROM inventory').fetchone()['n']
            out['assignedTotal'] = c.execute('SELECT COUNT(*) n FROM assigned').fetchone()['n']
            out['resellers'] = [{'name': r['name'], 'balance': money(r['coins']), 'password': r['plain'] or '',
                                 'prices': price_map(c, r['name'])}
                                for r in c.execute("SELECT name, coins, plain FROM users WHERE role='reseller' ORDER BY rowid")]
    if u['role'] != 'admin':
        for k in ('discord', 'admins', 'transactions'):
            out.pop(k, None)
    return jsonify(out)

@app.route('/api/stock', methods=['POST'])
def add_stock():
    u, err = need_perm('keys')
    if err:
        return err
    d = body()
    lines = [k.strip() for k in (d.get('keys') or []) if k and str(k).strip()]
    if not lines:
        return jsonify({'error': 'Paste at least one existing key.'}), 400
    added = 0
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        seen = {r['key'].lower() for r in c.execute('SELECT key FROM inventory')}
        seen |= {r['key'].lower() for r in c.execute('SELECT key FROM assigned')}
        for key in lines:
            if key.lower() in seen:
                continue
            seen.add(key.lower())
            c.execute('INSERT INTO inventory VALUES(?,?,?,?)', (uuid.uuid4().hex, d['product'], d['duration'], key))
            added += 1
        c.commit()
    if added:
        discord_send('orders', '📦 Stock added', [('📦 Product', d['product']), ('⏳ Subscription', d['duration']),
                                                 ('🔢 Keys added', added), ('🛡️ By', u['name'])], 'blue')
    return jsonify({'added': added})

@app.route('/api/assign', methods=['POST'])
def assign():
    u, err = need()
    if err:
        return err
    if u['role'] == 'customer':
        return jsonify({'error': 'Customer accounts cannot generate keys.'}), 403
    d = body()
    product, duration = d.get('product'), d.get('duration')
    try:
        qty = max(1, min(20, int(d.get('qty') or 1)))
    except (TypeError, ValueError):
        qty = 1
    with tx() as c:
        if u['role'] != 'admin' and is_maintenance(c):
            return jsonify({'error': 'The site is under maintenance. Please try again later.', 'maintenance': True}), 503
        if not valid_pair(c, product, duration):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        price = price_for(c, me['name'], product, duration)
        if price is None:
            return jsonify({'error': 'No price is set for this product and subscription yet.'}), 400
        avail = c.execute('SELECT * FROM inventory WHERE product=? AND duration=? ORDER BY rowid',
                          (product, duration)).fetchall()
        if len(avail) < qty:
            return jsonify({'error': f'Not enough keys in stock. Available: {len(avail)}'}), 400
        parent = me['parent'] or ''
        cost = None
        if parent:
            if c.execute('SELECT 1 FROM prices WHERE reseller=? AND product=? AND duration=?',
                         (me['name'], product, duration)).fetchone() is None:
                return jsonify({'error': 'No price is set for you on this item.'}), 400
            cost = price_for(c, parent, product, duration)
            if cost is None:
                return jsonify({'error': 'Your reseller has no price for this item yet.'}), 400
        total = money(price * qty)
        if parent:
            admin_share = money(cost * qty)
        else:
            admin_share = total
        margin = money(total - admin_share)
        if money(me['coins']) < total:
            return jsonify({'error': 'Insufficient balance. Required: ' + lkr(total), 'required': total}), 400
        now = sl_stamp()
        out = []
        for row in avail[:qty]:
            c.execute('INSERT INTO assigned VALUES(?,?,?,?,?,?)',
                      (uuid.uuid4().hex, row['product'], row['duration'], row['key'], me['name'], now))
            c.execute('DELETE FROM inventory WHERE id = ?', (row['id'],))
            out.append(row['key'])
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (total, me['name']))
        record_tx(c, me['name'], 'purchase', -total, me['name'], product, duration, qty, '\n'.join(out),
                  admin_share=admin_share, margin=margin, counterparty=parent)
        if parent and margin > 0:
            c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (margin, parent))
            record_tx(c, parent, 'margin', margin, me['name'], product, duration, qty, '',
                      note='Margin from ' + me['name'], admin_share=0, margin=margin, counterparty=me['name'])
        c.commit()
        bal = money(c.execute('SELECT coins FROM users WHERE name = ?', (me['name'],)).fetchone()['coins'])
    discord_send('orders', '🛒 Key purchased', [
        ('👤 User', me['name']), ('🎭 Role', u['role'].title()), ('📦 Product', product), ('⏳ Subscription', duration),
        ('🔢 Quantity', qty), ('💵 Price', lkr(price) + (' each' if qty > 1 else '')),
        ('💰 Total paid', lkr(total)), ('👛 Balance left', lkr(bal))], 'purple')
    return jsonify({'keys': out, 'total': total, 'balance': bal, 'price': price})

@app.route('/api/resellers', methods=['POST'])
def create_reseller():
    u, err = need_perm('resellers')
    if err:
        return err
    d = body()
    name = (d.get('name') or '').strip()
    pw = d.get('pass') or ''
    coins = max(0.0, money(d.get('coins') or 0))
    if not name or not pw:
        return jsonify({'error': 'Enter username and password.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'Username already exists.'}), 400
        c.execute('INSERT INTO users(name, pass, role, coins, plain) VALUES(?,?,?,?,?)',
                  (name, generate_password_hash(pw), 'reseller', coins, pw))
        if coins > 0:
            record_tx(c, name, 'topup', coins, u['name'], note='Starting balance')
        c.commit()
    discord_send('orders', '🆕 Reseller login created', [('👤 Username', name), ('👛 Starting balance', lkr(coins)), ('🛡️ By', u['name'])], 'blue')
    return jsonify({'ok': True})

@app.route('/api/resellers/<path:name>', methods=['DELETE'])
def delete_reseller(name):
    u, err = need_perm('resellers')
    if err:
        return err
    with tx() as c:
        if not c.execute("SELECT 1 FROM users WHERE name = ? AND role = 'reseller'", (name,)).fetchone():
            return jsonify({'error': 'Reseller not found.'}), 404
        c.execute('DELETE FROM users WHERE name = ?', (name,))
        c.execute('DELETE FROM prices WHERE reseller = ?', (name,))
        c.execute('DELETE FROM assigned WHERE owner = ?', (name,))
        c.execute('DELETE FROM sessions WHERE name = ?', (name,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/prices', methods=['POST'])
def set_price():
    u, err = need_perm('prices')
    if err:
        return err
    d = body()
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid price.'}), 400
    if amount < 0:
        return jsonify({'error': 'Enter a valid price.'}), 400
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        if not c.execute("SELECT 1 FROM users WHERE name = ? AND role = 'reseller'", (d.get('reseller'),)).fetchone():
            return jsonify({'error': 'Select a reseller.'}), 400
        c.execute('INSERT OR REPLACE INTO prices VALUES(?,?,?,?)', (d['reseller'], d['product'], d['duration'], amount))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/coins', methods=['POST'])
def change_coins():
    u, err = need_perm('balance')
    if err:
        return err
    d = body()
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        amount = 0.0
    if amount <= 0:
        return jsonify({'error': 'Select an account and enter a valid amount.'}), 400
    mode = d.get('mode')
    note = (d.get('note') or '').strip()[:120]
    with tx() as c:
        r = c.execute('SELECT * FROM users WHERE name = ?', (d.get('reseller'),)).fetchone()
        if not r:
            return jsonify({'error': 'Select an account and enter a valid amount.'}), 400
        if mode == 'remove' and money(r['coins']) < amount:
            return jsonify({'error': 'Insufficient balance.'}), 400
        delta = amount if mode == 'add' else -amount
        c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (delta, r['name']))
        record_tx(c, r['name'], 'topup' if mode == 'add' else 'deduct', delta, u['name'], note=note)
        c.commit()
        newbal = money(c.execute('SELECT coins FROM users WHERE name=?', (r['name'],)).fetchone()['coins'])
    discord_send('orders', ('💰 Balance added by admin' if mode == 'add' else '➖ Balance removed by admin'), [
        ('👤 Account', r['name']), ('💵 Amount', lkr(amount)), ('🛡️ By', u['name']),
        ('👛 New balance', lkr(newbal)), ('📝 Note', note or '-')], 'green' if mode == 'add' else 'red')
    return jsonify({'ok': True})

@app.route('/api/products', methods=['POST'])
def add_product():
    u, err = need_perm('products')
    if err:
        return err
    name = (body().get('name') or '').strip()[:60]
    if not name:
        return jsonify({'error': 'Type a product name.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM products WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'This product already exists.'}), 400
        pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM products').fetchone()['p']
        c.execute('INSERT INTO products VALUES(?,?)', (name, pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/products/<path:old>', methods=['PUT', 'DELETE'])
def product_one(old):
    u, err = need_perm('products')
    if err:
        return err
    with tx() as c:
        if not c.execute('SELECT 1 FROM products WHERE name = ?', (old,)).fetchone():
            return jsonify({'error': 'Product not found.'}), 404
        if request.method == 'DELETE':
            c.execute('DELETE FROM inventory WHERE product = ?', (old,))
            c.execute('DELETE FROM prices WHERE product = ?', (old,))
            c.execute('DELETE FROM product_prices WHERE product = ?', (old,))
            c.execute('DELETE FROM products WHERE name = ?', (old,))
        else:
            new = (body().get('name') or '').strip()[:60]
            if not new:
                return jsonify({'error': 'Type a product name.'}), 400
            if new != old and c.execute('SELECT 1 FROM products WHERE lower(name) = lower(?)', (new,)).fetchone():
                return jsonify({'error': 'This product already exists.'}), 400
            c.execute('UPDATE products SET name = ? WHERE name = ?', (new, old))
            c.execute('UPDATE inventory SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE assigned SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE prices SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE product_prices SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE transactions SET product = ? WHERE product = ?', (new, old))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/durations', methods=['POST'])
def add_duration():
    u, err = need('admin')
    if err:
        return err
    d = body()
    try:
        label, amt = build_label(d.get('amount') or 1, d.get('unit'))
        price = max(0.0, money(d.get('price') or 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid time and price.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
            return jsonify({'error': 'This duration already exists.'}), 400
        pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM durations').fetchone()['p']
        c.execute('INSERT INTO durations VALUES(?,?,?,?,?)', (label, amt, d['unit'], price, pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/durations/<path:old>', methods=['PUT', 'DELETE'])
def duration_one(old):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        if not c.execute('SELECT 1 FROM durations WHERE label = ?', (old,)).fetchone():
            return jsonify({'error': 'Duration not found.'}), 404
        if request.method == 'DELETE':
            if c.execute('SELECT 1 FROM inventory WHERE duration = ?', (old,)).fetchone():
                return jsonify({'error': "Remove this duration's keys from stock first."}), 400
            c.execute('DELETE FROM prices WHERE duration = ?', (old,))
            c.execute('DELETE FROM product_prices WHERE duration = ?', (old,))
            c.execute('DELETE FROM durations WHERE label = ?', (old,))
        else:
            d = body()
            try:
                label, amt = build_label(d.get('amount') or 1, d.get('unit'))
                price = max(0.0, money(d.get('price') or 0))
            except (TypeError, ValueError):
                return jsonify({'error': 'Enter a valid time and price.'}), 400
            if label != old and c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
                return jsonify({'error': 'This duration already exists.'}), 400
            c.execute('UPDATE durations SET label=?, amount=?, unit=?, price=? WHERE label = ?',
                      (label, amt, d['unit'], price, old))
            if label != old:
                c.execute('UPDATE inventory SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE assigned SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE prices SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE product_prices SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE transactions SET duration = ? WHERE duration = ?', (label, old))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/account', methods=['POST'])
def change_account():
    u, err = need('admin')
    if err:
        return err
    d = body()
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if not check_password_hash(me['pass'], d.get('currentPass') or ''):
            return jsonify({'error': 'Current password is wrong.'}), 400
        new_name = (d.get('newName') or '').strip() or me['name']
        if len(new_name) > 60:
            return jsonify({'error': 'Username is too long.'}), 400
        if new_name.lower() != me['name'].lower() and \
                c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (new_name,)).fetchone():
            return jsonify({'error': 'That username is taken.'}), 400
        new_pass = d.get('newPass') or ''
        if new_pass and len(new_pass) < 6:
            return jsonify({'error': 'New password must be at least 6 characters.'}), 400
        pw_hash = generate_password_hash(new_pass) if new_pass else me['pass']
        c.execute('UPDATE users SET name = ?, pass = ? WHERE name = ?', (new_name, pw_hash, me['name']))
        c.execute('UPDATE sessions SET name = ? WHERE name = ?', (new_name, me['name']))
        c.commit()
    return jsonify({'ok': True, 'name': new_name})


@app.route('/api/product-subs', methods=['POST'])
def product_sub_add():
    u, err = need_perm('subs')
    if err:
        return err
    d = body()
    if d.get('price') in (None, ''):
        return jsonify({'error': 'Enter a price.'}), 400
    try:
        label, amt = build_label(d.get('amount') or 1, d.get('unit'))
        price = money(d.get('price'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid time and price.'}), 400
    if price < 0:
        return jsonify({'error': 'Enter a valid price.'}), 400
    with tx() as c:
        if not c.execute('SELECT 1 FROM products WHERE name = ?', (d.get('product'),)).fetchone():
            return jsonify({'error': 'Choose a product first.'}), 400
        if not c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
            pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM durations').fetchone()['p']
            c.execute('INSERT INTO durations VALUES(?,?,?,?,?)', (label, amt, d['unit'], 0, pos))
        c.execute('INSERT OR REPLACE INTO product_prices VALUES(?,?,?)', (d['product'], label, price))
        c.commit()
    return jsonify({'ok': True, 'label': label})

@app.route('/api/product-prices', methods=['POST', 'DELETE'])
def product_price():
    u, err = need_perm('subs')
    if err:
        return err
    d = body()
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and subscription.'}), 400
        if request.method == 'DELETE':
            if c.execute('SELECT 1 FROM inventory WHERE product=? AND duration=?', (d['product'], d['duration'])).fetchone():
                return jsonify({'error': "Remove this subscription's keys from stock first."}), 400
            c.execute('DELETE FROM product_prices WHERE product=? AND duration=?', (d['product'], d['duration']))
            c.execute('DELETE FROM prices WHERE product=? AND duration=?', (d['product'], d['duration']))
            if not c.execute('SELECT 1 FROM product_prices WHERE duration=?', (d['duration'],)).fetchone() and \
               not c.execute('SELECT 1 FROM inventory WHERE duration=?', (d['duration'],)).fetchone():
                c.execute('DELETE FROM durations WHERE label=?', (d['duration'],))
        else:
            try:
                price = money(d.get('price'))
            except (TypeError, ValueError):
                return jsonify({'error': 'Enter a valid price.'}), 400
            if price < 0 or d.get('price') in (None, ''):
                return jsonify({'error': 'Enter a valid price.'}), 400
            c.execute('INSERT OR REPLACE INTO product_prices VALUES(?,?,?)', (d['product'], d['duration'], price))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/password', methods=['POST'])
def change_password():
    u, err = need()
    if err:
        return err
    d = body()
    new_pass = d.get('newPass') or ''
    if len(new_pass) < 6:
        return jsonify({'error': 'New password must be at least 6 characters.'}), 400
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if not check_password_hash(me['pass'], d.get('currentPass') or ''):
            return jsonify({'error': 'Current password is wrong.'}), 400
        c.execute('UPDATE users SET pass = ?, plain = ? WHERE name = ?',
                  (generate_password_hash(new_pass), new_pass, me['name']))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/admin/financial-perms', methods=['POST'])
def save_financial_perms():
    u, err = need('admin')
    if err:
        return err
    d = body()
    perms = {k: bool(d.get(k)) for k in PERM_KEYS}
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('financial_perms',?)", (json.dumps(perms),))
        c.commit()
    return jsonify({'ok': True, 'perms': perms})

@app.route('/api/admins', methods=['POST'])
def create_admin_user():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = (d.get('name') or '').strip()[:60]
    password = d.get('pass') or ''
    if not name or len(password) < 6:
        return jsonify({'error': 'Enter a username and a password of at least 6 characters.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(name)=lower(?)', (name,)).fetchone():
            return jsonify({'error': 'That username already exists.'}), 400
        c.execute('INSERT INTO users(name,pass,role,coins,plain) VALUES(?,?,?,?,?)',
                  (name, generate_password_hash(password), 'financial' if str(d.get('role') or '') == 'financial' else 'admin', 0, ''))
        c.commit()
    return jsonify({'ok': True, 'name': name})

@app.route('/api/admin/settings', methods=['POST'])
def save_portal_settings():
    u, err = need('admin')
    if err:
        return err
    d = body()
    instructions = (d.get('paymentInstructions') or '').strip()[:2000]
    email = (d.get('supportEmail') or '').strip()[:254]
    if email and ('@' not in email or ' ' in email):
        return jsonify({'error': 'Enter a valid support email address.'}), 400
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', ('payment_instructions', instructions))
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', ('support_email', email))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/topups', methods=['POST'])
def submit_topup():
    u, err = need()
    if err:
        return err
    if u['role'] not in ('reseller', 'customer'):
        return jsonify({'error': 'Only reseller and customer accounts can request wallet top-ups.'}), 403
    try:
        amount = money(request.form.get('amount'))
    except (TypeError, ValueError):
        amount = 0
    method = (request.form.get('method') or '').strip()[:60]
    reference = (request.form.get('reference') or '').strip()[:120]
    proof = request.files.get('proof')
    if amount <= 0 or not method or not proof:
        return jsonify({'error': 'Enter an amount, payment method and screenshot.'}), 400
    if not proof.mimetype.startswith('image/'):
        return jsonify({'error': 'Payment proof must be an image.'}), 400
    data = proof.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        return jsonify({'error': 'Screenshot must be 5 MB or smaller.'}), 400
    with tx() as c:
        lim_row = c.execute('SELECT topup_limit FROM users WHERE name = ?', (u['name'],)).fetchone()
        limit = money(lim_row['topup_limit']) if lim_row and lim_row['topup_limit'] else 0
        if limit > 0:
            used = money(c.execute("SELECT COALESCE(SUM(amount),0) FROM topup_requests WHERE user = ? AND status IN ('pending','approved')",
                                   (u['name'],)).fetchone()[0])
            if money(used + amount) > limit:
                return jsonify({'error': 'This top-up goes over your limit of ' + lkr(limit) + '. Already used: ' + lkr(used) + '.'}), 400
        rid = uuid.uuid4().hex
        c.execute('INSERT INTO topup_requests(id,user,amount,method,reference,status,created,screenshot,screenshot_name,screenshot_type) VALUES(?,?,?,?,?,?,?,?,?,?)',
                  (rid, u['name'], amount, method, reference, 'pending', sl_stamp(),
                   sqlite3.Binary(data), os.path.basename(proof.filename or 'proof'), proof.mimetype))
        c.commit()
    discord_send('orders', '💳 New top-up request — waiting for admin', [
        ('👤 User', u['name']), ('💵 Amount to add', lkr(amount)), ('🏦 Method', method),
        ('🧾 Reference', reference or '-'), ('📌 Status', 'Pending approval')], 'amber')
    return jsonify({'ok': True, 'id': rid})

@app.route('/api/admin/topups/<rid>/proof')
def topup_proof(rid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        row = c.execute('SELECT screenshot,screenshot_name,screenshot_type FROM topup_requests WHERE id=?', (rid,)).fetchone()
    if not row or not row['screenshot']:
        return jsonify({'error': 'Payment proof not found.'}), 404
    return Response(row['screenshot'], mimetype=row['screenshot_type'] or 'application/octet-stream',
                    headers={'Content-Disposition': 'inline; filename="' + (row['screenshot_name'] or 'proof').replace('"','') + '"', 'X-Content-Type-Options': 'nosniff'})

@app.route('/api/admin/topups/<rid>/approve', methods=['POST'])
def approve_topup(rid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        row = c.execute('SELECT * FROM topup_requests WHERE id=?', (rid,)).fetchone()
        if not row:
            return jsonify({'error': 'Request not found.'}), 404
        if row['status'] != 'pending':
            return jsonify({'error': 'This request has already been reviewed.'}), 409
        user = c.execute('SELECT name FROM users WHERE name=? AND role=\'reseller\'', (row['user'],)).fetchone()
        if not user:
            return jsonify({'error': 'Reseller account no longer exists.'}), 404
        c.execute('UPDATE users SET coins=coins+? WHERE name=?', (row['amount'], row['user']))
        c.execute("UPDATE topup_requests SET status='approved',reviewed_by=?,reviewed_at=?,admin_note='Wallet credited' WHERE id=?",
                  (u['name'], sl_stamp(), rid))
        record_tx(c, row['user'], 'topup', row['amount'], u['name'], note='Approved wallet top-up · ' + row['method'])
        c.commit()
        newbal = money(c.execute('SELECT coins FROM users WHERE name=?', (row['user'],)).fetchone()['coins'])
    discord_send('orders', '✅ Top-up approved', [
        ('👤 User', row['user']), ('💵 Amount added', lkr(row['amount'])), ('🏦 Method', row['method']),
        ('🛡️ Approved by', u['name']), ('👛 New balance', lkr(newbal))], 'green')
    return jsonify({'ok': True})

@app.route('/api/admin/topups/<rid>/reject', methods=['POST'])
def reject_topup(rid):
    u, err = need('admin')
    if err:
        return err
    note = (body().get('note') or 'Payment could not be verified.').strip()[:300]
    with tx() as c:
        row = c.execute('SELECT status,user,amount,method FROM topup_requests WHERE id=?', (rid,)).fetchone()
        if not row:
            return jsonify({'error': 'Request not found.'}), 404
        if row['status'] != 'pending':
            return jsonify({'error': 'This request has already been reviewed.'}), 409
        c.execute("UPDATE topup_requests SET status='rejected',reviewed_by=?,reviewed_at=?,admin_note=? WHERE id=?",
                  (u['name'], sl_stamp(), note, rid))
        c.commit()
    discord_send('orders', '❌ Top-up rejected', [
        ('👤 User', row['user']), ('💵 Amount', lkr(row['amount'])), ('🏦 Method', row['method']),
        ('🛡️ Rejected by', u['name']), ('📝 Reason', note)], 'red')
    return jsonify({'ok': True})

@app.route('/api/support', methods=['POST'])
def create_support_ticket():
    u, err = need()
    if err:
        return err
    if u['role'] != 'reseller':
        return jsonify({'error': 'Only reseller accounts can open support tickets.'}), 403
    d = body()
    subject = (d.get('subject') or '').strip()[:100]
    message = (d.get('message') or '').strip()[:3000]
    category = (d.get('category') or 'Other').strip()[:60]
    if not subject or not message:
        return jsonify({'error': 'Enter a subject and message.'}), 400
    now = sl_stamp()
    with tx() as c:
        tid = uuid.uuid4().hex
        c.execute('INSERT INTO support_tickets VALUES(?,?,?,?,?,?,?)', (tid, u['name'], subject, category, 'open', now, now))
        c.execute('INSERT INTO support_messages VALUES(?,?,?,?,?,?)', (uuid.uuid4().hex, tid, u['name'], 'reseller', message, now))
        c.commit()
    discord_send('orders', '🎫 New support ticket', [('👤 User', u['name']), ('📂 Category', category),
                                                     ('📝 Subject', subject), ('💬 Message', message[:300])], 'blue')
    return jsonify({'ok': True, 'id': tid})

@app.route('/api/support/<tid>/reply', methods=['POST'])
def reply_support_ticket(tid):
    u, err = need()
    if err:
        return err
    message = (body().get('message') or '').strip()[:3000]
    if not message:
        return jsonify({'error': 'Type a message.'}), 400
    now = sl_stamp()
    with tx() as c:
        ticket = c.execute('SELECT * FROM support_tickets WHERE id=?', (tid,)).fetchone()
        if not ticket:
            return jsonify({'error': 'Support request not found.'}), 404
        if u['role'] != 'admin' and ticket['user'] != u['name']:
            return jsonify({'error': 'Not allowed.'}), 403
        role = 'admin' if u['role'] == 'admin' else 'reseller'
        status = 'answered' if role == 'admin' else 'open'
        c.execute('INSERT INTO support_messages VALUES(?,?,?,?,?,?)', (uuid.uuid4().hex, tid, u['name'], role, message, now))
        c.execute('UPDATE support_tickets SET status=?,updated=? WHERE id=?', (status, now, tid))
        c.commit()
    if role == 'reseller':
        discord_send('orders', '💬 Support reply from reseller', [('👤 User', u['name']), ('📝 Subject', ticket['subject']),
                                                                  ('💬 Message', message[:300])], 'blue')
    return jsonify({'ok': True})

@app.route('/api/admin/downloads', methods=['POST'])
def add_download():
    u, err = need('admin')
    if err:
        return err
    title = (request.form.get('title') or '').strip()[:120]
    product = (request.form.get('product') or '').strip()[:80]
    url = (request.form.get('url') or '').strip()[:1000]
    upload = request.files.get('file')
    if not product:
        return jsonify({'error': 'Enter the product name.'}), 400
    if not title:
        return jsonify({'error': 'Enter a download title.'}), 400
    if url and not url.lower().startswith(('https://','http://')):
        return jsonify({'error': 'Download links must start with http:// or https://.'}), 400
    data = None
    filename = None
    mimetype = None
    if upload:
        data = upload.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            return jsonify({'error': 'File must be 8 MB or smaller.'}), 400
        filename = os.path.basename(upload.filename or 'download.bin')[:200]
        mimetype = upload.mimetype or 'application/octet-stream'
    if not url and not data:
        return jsonify({'error': 'Add an external link or upload a file.'}), 400
    with tx() as c:
        c.execute('INSERT INTO downloads(id,title,product,url,file_data,file_name,file_type,created) VALUES(?,?,?,?,?,?,?,?)',
                  (uuid.uuid4().hex, title, product, url, sqlite3.Binary(data) if data is not None else None,
                   filename, mimetype, sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/downloads/<did>/file')
def download_file(did):
    u, err = need()
    if err:
        return err
    if u['role'] != 'admin':
        with tx() as c:
            lock = c.execute('SELECT download_locked FROM users WHERE name = ?', (u['name'],)).fetchone()
        if lock and lock['download_locked']:
            return jsonify({'error': 'Downloads are locked on your account. Contact the admin.'}), 403
    with tx() as c:
        row = c.execute('SELECT file_data,file_name,file_type,COALESCE(tier,0) AS tier FROM downloads WHERE id=?', (did,)).fetchone()
        if row and u['role'] != 'admin':
            lv = unlock_state(c, u['name'])
            if lv['account_locked'] or row['tier'] > lv['level']:
                return jsonify({'error': 'This download is locked. Top up to unlock it.'}), 403
    if not row or not row['file_data']:
        return jsonify({'error': 'File not found.'}), 404
    filename = (row['file_name'] or 'download').replace('"','')
    return Response(row['file_data'], mimetype=row['file_type'] or 'application/octet-stream',
                    headers={'Content-Disposition': 'attachment; filename="' + filename + '"', 'X-Content-Type-Options': 'nosniff'})

@app.route('/api/admin/downloads/<did>', methods=['DELETE'])
def delete_download(did):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        c.execute('DELETE FROM downloads WHERE id=?', (did,))
        c.commit()
    return jsonify({'ok': True})

BACKUP_TABLES = ['users', 'products', 'durations', 'product_prices', 'prices', 'inventory', 'assigned', 'transactions', 'settings', 'topup_requests', 'support_tickets', 'support_messages', 'downloads']

@app.route('/api/admin/backup')
def make_backup():
    u, err = need('admin')
    if err:
        return err
    import gzip
    raw = json.dumps(build_backup_data(), separators=(',', ':')).encode('utf-8')
    stamp = now_sl().strftime('%Y%m%d-%H%M')
    if request.args.get('gz') == '1':
        return Response(gzip.compress(raw, compresslevel=6), mimetype='application/gzip',
                        headers={'Content-Disposition': f'attachment; filename="ShadowX-backup-{stamp}.json.gz"'})
    return Response(raw, mimetype='application/json',
                    headers={'Content-Disposition': f'attachment; filename="ShadowX-backup-{stamp}.json"'})

@app.route('/api/admin/restore', methods=['POST'])
def restore_backup():
    u, err = need('admin')
    if err:
        return err
    import gzip
    raw = request.get_data(cache=True)
    if raw[:2] == b'\x1f\x8b':
        try:
            raw = gzip.decompress(raw)
        except Exception:
            return jsonify({'error': 'This file is not valid. Use the .json or .json.gz backup file.'}), 400
    try:
        data = json.loads(raw.decode('utf-8'))
    except Exception:
        return jsonify({'error': 'This file is not valid. Use the .json or .json.gz backup file.'}), 400
    if not isinstance(data, dict):
        return jsonify({'error': 'This file is not valid. Use the .json or .json.gz backup file.'}), 400
    if data.get('app') != 'ShadowXcheatZz dashboard':
        return jsonify({'error': 'This file is not a dashboard backup.'}), 400
    RESTORE_COLS = {
        'users': ['name', 'pass', 'role', 'coins', 'plain', 'parent', 'email', 'avatar'],
        'products': ['name', 'pos'], 'durations': ['label', 'amount', 'unit', 'price', 'pos'],
        'product_prices': ['product', 'duration', 'price'], 'prices': ['reseller', 'product', 'duration', 'amount'],
        'inventory': ['id', 'product', 'duration', 'key'], 'assigned': ['id', 'product', 'duration', 'key', 'owner', 'date'],
        'transactions': ['id', 'time', 'user', 'kind', 'amount', 'product', 'duration', 'qty', 'by', 'keys', 'balance', 'note',
                         'admin_share', 'margin', 'counterparty'],
        'settings': ['key', 'value'],
        'topup_requests': ['id', 'user', 'amount', 'method', 'reference', 'status', 'created', 'screenshot', 'screenshot_name',
                           'screenshot_type', 'reviewed_by', 'reviewed_at', 'admin_note'],
        'support_tickets': ['id', 'user', 'subject', 'category', 'status', 'created', 'updated'],
        'support_messages': ['id', 'ticket_id', 'sender', 'role', 'message', 'created'],
        'downloads': ['id', 'title', 'product', 'url', 'file_data', 'file_name', 'file_type', 'created'],
    }
    def bulk(c, verb, table, rows):
        # one executemany per table: far fewer round trips than row-by-row inserts
        if not rows:
            return
        present = [k for k in RESTORE_COLS[table] if k in rows[0]]
        if not present:
            return
        sql = verb + ' INTO ' + table + '(' + ', '.join(present) + ') VALUES(' + ', '.join('?' * len(present)) + ')'
        c.executemany(sql, [tuple(r.get(k) for k in present) for r in rows])

    counts = {}
    with tx() as c:
        # restore is a single write job: skip per-write disk syncs and keep temp data in memory
        c.execute('PRAGMA synchronous=OFF')
        c.execute('PRAGMA temp_store=MEMORY')
        c.execute('PRAGMA cache_size=-65536')

        user_rows = []
        for r in data.get('users', []):
            if r.get('role') not in ('admin', 'reseller', 'customer') or not r.get('name') or not r.get('pass'):
                continue
            if r.get('role') == 'admin' and r.get('name') == u['name']:
                c.execute('UPDATE users SET coins = ? WHERE name = ?', (money(r.get('coins')), u['name']))
                counts['admin wallet'] = 1
                continue
            user_rows.append({'name': r['name'], 'pass': r['pass'], 'role': r['role'], 'coins': money(r.get('coins')),
                              'plain': r.get('plain') or '', 'parent': r.get('parent') or '',
                              'email': r.get('email') or '', 'avatar': r.get('avatar') or ''})
        bulk(c, 'INSERT OR REPLACE', 'users', user_rows)
        counts['accounts'] = len(user_rows)

        for t in ['products', 'durations', 'product_prices', 'prices']:
            rows = data.get(t, [])
            bulk(c, 'INSERT OR REPLACE', t, rows)
            counts[t] = len(rows)
        for t in ['inventory', 'assigned', 'transactions']:
            rows = data.get(t, [])
            bulk(c, 'INSERT OR IGNORE', t, rows)
            counts[t] = len(rows)
        for t in ['settings', 'topup_requests', 'support_tickets', 'support_messages', 'downloads']:
            rows = []
            for raw in data.get(t, []):
                item = dict(raw)
                for field in ('screenshot', 'file_data'):
                    if item.pop(field + '_base64', False) and item.get(field):
                        try:
                            item[field] = sqlite3.Binary(base64.b64decode(item[field], validate=True))
                        except Exception:
                            item[field] = None
                rows.append(item)
            bulk(c, 'INSERT OR REPLACE', t, rows)
            counts[t] = len(rows)
        c.commit()
    return jsonify({'ok': True, 'counts': counts})


@app.route('/api/admin/discord', methods=['POST'])
def save_discord():
    u, err = need('admin')
    if err:
        return err
    d = body()
    clean = {}
    for kind in HOOK_KEYS:
        if kind not in d:
            continue
        url = (d.get(kind) or '').strip()
        if url and not HOOK_RE.match(url):
            return jsonify({'error': HOOK_LABELS[kind] + ' link must be a Discord webhook URL (https://discord.com/api/webhooks/...).'}), 400
        clean[kind] = url
    with tx() as c:
        for kind, url in clean.items():
            c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', (HOOK_KEYS[kind], url))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/admin/discord/test', methods=['POST'])
def test_discord():
    u, err = need('admin')
    if err:
        return err
    kind = body().get('kind')
    if kind not in HOOK_KEYS:
        return jsonify({'error': 'Unknown webhook.'}), 400
    title = {'orders': '✅ Test — payments & orders hook works', 'online': '✅ Test — online activity hook works'}.get(kind, '✅ Test — backup hook works')
    ok, msg = discord_send(kind, title, [('🛡️ Sent by', u['name']), ('ℹ️ Info', 'Save the link first, then test.')], 'green', sync=True)
    return jsonify({'ok': ok, 'message': msg}), (200 if ok else 400)

@app.route('/api/admin/analytics')
def analytics():
    u, err = need('admin')
    if err:
        return err
    try:
        days = int(request.args.get('days', 30))
    except ValueError:
        days = 30
    days = days if days in (1, 7, 30, 90) else 30
    today = now_sl().date()
    start = today - timedelta(days=days - 1)
    start_s = start.strftime('%Y-%m-%d')
    out = {'days': days, 'start': start_s}
    with tx() as c:
        tx_rows = c.execute('SELECT time,user,kind,amount,product,duration,qty,by,note FROM transactions '
                            'WHERE substr(time,1,10) >= ? ORDER BY rowid', (start_s,)).fetchall()
        series = {}
        for i in range(days):
            dstr = (start + timedelta(days=i)).strftime('%Y-%m-%d')
            series[dstr] = {'date': dstr, 'revenue': 0.0, 'keys': 0, 'orders': 0, 'topups': 0.0}
        prod, res, hours = {}, {}, [0] * 24
        rev = keys = orders = approved = manual = removed = 0.0
        for t in tx_rows:
            day = (t['time'] or '')[:10]
            row = series.get(day)
            if t['kind'] == 'purchase':
                amt = -float(t['amount'] or 0)
                q = int(t['qty'] or 0)
                rev += amt; keys += q; orders += 1
                if row:
                    row['revenue'] += amt; row['keys'] += q; row['orders'] += 1
                p = prod.setdefault(t['product'] or '-', {'name': t['product'] or '-', 'revenue': 0.0, 'keys': 0})
                p['revenue'] += amt; p['keys'] += q
                r = res.setdefault(t['user'], {'name': t['user'], 'revenue': 0.0, 'keys': 0, 'orders': 0})
                r['revenue'] += amt; r['keys'] += q; r['orders'] += 1
                try:
                    hours[int((t['time'] or '')[11:13])] += 1
                except ValueError:
                    pass
            elif t['kind'] == 'topup':
                amt = float(t['amount'] or 0)
                if (t['note'] or '').startswith('Approved wallet top-up'):
                    approved += amt
                else:
                    manual += amt
                if row:
                    row['topups'] += amt
            elif t['kind'] == 'deduct':
                removed += -float(t['amount'] or 0)
        topups = c.execute('SELECT user,amount,method,status,created FROM topup_requests '
                           'WHERE substr(created,1,10) >= ?', (start_s,)).fetchall()
        methods = {}
        for r in topups:
            if r['status'] == 'approved':
                m = methods.setdefault(r['method'] or 'Other', {'name': r['method'] or 'Other', 'amount': 0.0, 'count': 0})
                m['amount'] += float(r['amount'] or 0); m['count'] += 1
        pend = c.execute("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM topup_requests WHERE status='pending'").fetchone()
        act = c.execute('SELECT time,user,role,event,detail FROM activity WHERE substr(time,1,10) >= ? ORDER BY id DESC LIMIT 400',
                        (start_s,)).fetchall()
        logins = [a for a in act if a['event'] == 'login']
        feed = []
        for a in act[:30]:
            feed.append({'time': a['time'], 'user': a['user'], 'kind': a['event'], 'text': a['detail'] or ''})
        for t in c.execute('SELECT time,user,kind,amount,product,duration,qty,note FROM transactions ORDER BY rowid DESC LIMIT 30'):
            text = ''
            if t['kind'] == 'purchase':
                text = '%s · %s × %s' % (t['product'], t['duration'], t['qty'])
            else:
                text = t['note'] or ''
            feed.append({'time': t['time'], 'user': t['user'], 'kind': t['kind'], 'amount': float(t['amount'] or 0), 'text': text})
        feed.sort(key=lambda x: x['time'] or '', reverse=True)
        stock = [dict(r) for r in c.execute('SELECT product, duration, COUNT(*) AS count FROM inventory GROUP BY product, duration ORDER BY count')]
        liability = c.execute("SELECT COALESCE(SUM(coins),0) s, COUNT(*) n FROM users WHERE role='reseller'").fetchone()
        stock_total = c.execute('SELECT COUNT(*) n FROM inventory').fetchone()['n']
        sold_total = c.execute('SELECT COUNT(*) n FROM assigned').fetchone()['n']
    now = time.time()
    online = sorted([n for n, ts in LAST_SEEN.items() if now - ts <= ONLINE_SECONDS])
    out.update({
        'totals': {'revenue': rev, 'keys': int(keys), 'orders': int(orders), 'topupApproved': approved, 'topupManual': manual,
                   'removed': removed, 'logins': len(logins), 'activeUsers': len({a['user'] for a in logins}),
                   'pendingCount': pend['n'], 'pendingAmount': float(pend['s']), 'walletTotal': float(liability['s']),
                   'resellers': liability['n'], 'stockLeft': stock_total, 'keysSoldAllTime': sold_total},
        'series': list(series.values()),
        'products': sorted(prod.values(), key=lambda x: -x['revenue'])[:6],
        'resellers': sorted(res.values(), key=lambda x: -x['revenue'])[:6],
        'methods': sorted(methods.values(), key=lambda x: -x['amount']),
        'hours': hours, 'online': online, 'lowStock': [x for x in stock if x['count'] <= 3][:8],
        'feed': feed[:25]})
    return jsonify(out)

# ===== Automatic backup to Discord =====
def build_backup_data():
    data = {'app': 'ShadowXcheatZz dashboard', 'version': 2,
            'created': datetime.now().isoformat(timespec='seconds')}
    with tx() as c:
        for t in BACKUP_TABLES:
            rows = []
            for row in c.execute(f'SELECT * FROM {t}'):
                item = dict(row)
                for field in ('screenshot', 'file_data'):
                    if isinstance(item.get(field), (bytes, bytearray)):
                        item[field] = base64.b64encode(item[field]).decode('ascii')
                        item[field + '_base64'] = True
                rows.append(item)
            data[t] = rows
    return data

def get_setting(key, default=''):
    try:
        with tx() as c:
            r = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return r['value'] if r and r['value'] is not None else default
    except Exception:
        return default

def set_setting(key, value):
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', (key, str(value)))
        c.commit()

def send_backup_to_discord():
    hook = get_hook('backup')
    if not hook:
        return False, 'No backup webhook saved yet.'
    import gzip
    packed = gzip.compress(json.dumps(build_backup_data()).encode('utf-8'))
    size = round(len(packed) / 1048576, 2)
    if len(packed) > 9.5 * 1024 * 1024:
        return False, f'Backup is {size} MB, which is over Discord\'s 10 MB limit.'
    name = 'ShadowX-backup-' + now_sl().strftime('%Y%m%d-%H%M') + '.json.gz'
    payload = {'username': 'dashboard storage',
               'content': '🗄️ Automatic backup · ' + sl_pretty() + ' · ' + str(size) + ' MB'}
    boundary = '----shadowx' + uuid.uuid4().hex
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
            f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="{name}"\r\n'
            f'Content-Type: application/gzip\r\n\r\n').encode('utf-8')
    tail = f'\r\n--{boundary}--\r\n'.encode('utf-8')
    req = urllib.request.Request(hook, data=head + packed + tail,
                                 headers={'Content-Type': 'multipart/form-data; boundary=' + boundary,
                                          'User-Agent': 'DiscordBot (shadowx-dashboard, 1.0)'})
    try:
        urllib.request.urlopen(req, timeout=60).read()
        set_setting('discord_backup_last', str(int(time.time())))
        return True, 'Backup sent to Discord.'
    except Exception as e:
        return False, 'Discord refused the backup: ' + str(e)[:160]

def backup_scheduler():
    while True:
        try:
            hours = float(get_setting('discord_backup_hours', '2') or 2)
            last = float(get_setting('discord_backup_last', '0') or 0)
            if get_hook('backup') and time.time() - last >= hours * 3600:
                ok, msg = send_backup_to_discord()
                if not ok:
                    app.logger.warning('Discord backup failed: %s', msg)
        except Exception as e:
            app.logger.warning('Backup scheduler error: %s', e)
        time.sleep(60)

@app.route('/api/admin/backup-schedule', methods=['GET'])
def get_backup_schedule():
    u, err = need('admin')
    if err:
        return err
    return jsonify({'hours': float(get_setting('discord_backup_hours', '2') or 2)})

@app.route('/api/admin/backup-schedule', methods=['POST'])
def save_backup_schedule():
    u, err = need('admin')
    if err:
        return err
    try:
        hours = float(body().get('hours'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a number of hours.'}), 400
    if not (0.5 <= hours <= 168):
        return jsonify({'error': 'Choose between 0.5 and 168 hours.'}), 400
    set_setting('discord_backup_hours', hours)
    return jsonify({'ok': True, 'hours': hours})

@app.route('/api/admin/backup-now', methods=['POST'])
def backup_now():
    u, err = need('admin')
    if err:
        return err
    ok, msg = send_backup_to_discord()
    return jsonify({'ok': ok, 'message': msg}), (200 if ok else 400)


# ---------- Sub-resellers, transfers, sub-reseller prices, admin accounts ----------
@app.route('/api/subresellers', methods=['POST'])
def create_subreseller():
    u, err = need('reseller')
    if err:
        return err
    d = body()
    name = (d.get('name') or '').strip()
    pw = d.get('pass') or ''
    if not USERNAME_RE.fullmatch(name):
        return jsonify({'error': 'Username: 3-30 characters (letters, numbers, _ . -).'}), 400
    if len(pw) < 6 or len(pw) > 64:
        return jsonify({'error': 'Password must be 6-64 characters.'}), 400
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if me['parent']:
            return jsonify({'error': 'Sub-resellers cannot create sub-resellers.'}), 403
        lim = me['sub_limit'] if me['sub_limit'] is not None else -1
        if lim >= 0:
            cnt = c.execute('SELECT COUNT(*) FROM users WHERE parent = ?', (me['name'],)).fetchone()[0]
            if cnt >= lim:
                return jsonify({'error': 'You have reached your sub-reseller limit of ' + str(lim) + '.'}), 403
        if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'That username is taken.'}), 400
        c.execute('INSERT INTO users(name, pass, role, coins, plain, parent) VALUES(?,?,?,?,?,?)',
                  (name, generate_password_hash(pw), 'reseller', 0, '', me['name']))
        c.commit()
    log_activity(u['name'], 'reseller', 'subreseller', 'Created sub-reseller ' + name)
    return jsonify({'ok': True})

@app.route('/api/transfer', methods=['POST'])
def transfer_to_sub():
    u, err = need('reseller')
    if err:
        return err
    d = body()
    to = (d.get('to') or '').strip()
    note = (d.get('note') or '').strip()[:120]
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        amount = 0.0
    if amount <= 0:
        return jsonify({'error': 'Enter a valid amount.'}), 400
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if me['parent']:
            return jsonify({'error': "Sub-resellers don't have sub-reseller access."}), 403
        sub = c.execute('SELECT * FROM users WHERE name = ?', (to,)).fetchone()
        if not sub or sub['parent'] != me['name'] or sub['role'] != 'reseller':
            return jsonify({'error': 'You can only send money to your own sub-resellers.'}), 403
        if money(me['coins']) < amount:
            return jsonify({'error': 'Insufficient balance.'}), 400
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (amount, me['name']))
        c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (amount, sub['name']))
        record_tx(c, me['name'], 'transfer_out', -amount, me['name'], note=note, counterparty=sub['name'])
        record_tx(c, sub['name'], 'transfer_in', amount, me['name'], note=note, counterparty=me['name'])
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/sub-prices', methods=['POST'])
def set_sub_price():
    u, err = need('reseller')
    if err:
        return err
    d = body()
    sub_name = (d.get('sub') or '').strip()
    product, duration = d.get('product'), d.get('duration')
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid price.'}), 400
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if me['parent']:
            return jsonify({'error': "Sub-resellers don't have sub-reseller access."}), 403
        if not valid_pair(c, product, duration):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        sub = c.execute('SELECT * FROM users WHERE name = ?', (sub_name,)).fetchone()
        if not sub or sub['parent'] != me['name']:
            return jsonify({'error': 'Select one of your sub-resellers.'}), 403
        cost = price_for(c, me['name'], product, duration)
        if cost is None:
            return jsonify({'error': 'No cost price is set for you on this item yet.'}), 400
        if amount < cost:
            return jsonify({'error': 'Price cannot be lower than your cost (' + lkr(cost) + ').'}), 400
        c.execute('INSERT OR REPLACE INTO prices VALUES(?,?,?,?)', (sub['name'], product, duration, amount))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/sub-prices', methods=['DELETE'])
def remove_sub_price():
    u, err = need('reseller')
    if err:
        return err
    d = body()
    sub_name = (d.get('sub') or '').strip()
    product, duration = d.get('product'), d.get('duration')
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if me['parent']:
            return jsonify({'error': "Sub-resellers don't have sub-reseller access."}), 403
        sub = c.execute('SELECT * FROM users WHERE name = ?', (sub_name,)).fetchone()
        if not sub or sub['parent'] != me['name']:
            return jsonify({'error': 'Select one of your sub-resellers.'}), 403
        c.execute('DELETE FROM prices WHERE reseller = ? AND product = ? AND duration = ?',
                  (sub['name'], product, duration))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/my/subs')
def my_subs():
    u, err = need('reseller')
    if err:
        return err
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if me['parent']:
            return jsonify({'subs': [], 'items': [], 'sub_prices': []})
        subs = [dict(r) for r in c.execute('SELECT name, coins FROM users WHERE parent = ? ORDER BY name', (me['name'],))]
        sub_prices = [dict(r) for r in c.execute(
            'SELECT p.reseller AS sub, p.product, p.duration, p.amount FROM prices p '
            'JOIN users u ON u.name = p.reseller WHERE u.parent = ? ORDER BY p.reseller, p.product, p.duration',
            (me['name'],))]
        products, details = catalog(c)
        items = []
        for p in products:
            for d in details:
                cost = price_for(c, me['name'], p, d['label'])
                if cost is not None:
                    items.append({'product': p, 'duration': d['label'], 'cost': cost})
    return jsonify({'subs': subs, 'items': items, 'sub_prices': sub_prices,
                    'limit': me['sub_limit'] if me['sub_limit'] is not None else -1, 'count': len(subs)})

@app.route('/api/admin/account', methods=['POST'])
def admin_edit_account():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = str(d.get('name') or '').strip()
    new_name = str(d.get('newName') or '').strip() or name
    email = str(d.get('email') or '').strip().lower()
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (name,)).fetchone()
        if not me:
            return jsonify({'error': 'Account not found.'}), 404
        if new_name != me['name']:
            if not USERNAME_RE.fullmatch(new_name):
                return jsonify({'error': 'Username: 3-30 characters (letters, numbers, _ . -).'}), 400
            if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?) AND name <> ?', (new_name, me['name'])).fetchone():
                return jsonify({'error': 'That username is taken.'}), 400
        if email:
            if not EMAIL_RE.fullmatch(email) or len(email) > 120:
                return jsonify({'error': 'Enter a valid email address.'}), 400
            if c.execute('SELECT 1 FROM users WHERE lower(email) = ? AND name <> ?', (email, me['name'])).fetchone():
                return jsonify({'error': 'That email is already used by another account.'}), 400
        if new_name != me['name']:
            rename_user(c, me['name'], new_name)
        c.execute('UPDATE users SET email = ? WHERE name = ?', (email, new_name))
        if 'subLimit' in d:
            try:
                lim = int(d.get('subLimit'))
            except (TypeError, ValueError):
                return jsonify({'error': 'Sub-reseller limit must be a number (-1 for unlimited).'}), 400
            c.execute('UPDATE users SET sub_limit = ? WHERE name = ?', (max(lim, -1), new_name))
        if 'downloadLocked' in d:
            c.execute('UPDATE users SET download_locked = ? WHERE name = ?',
                      (1 if d.get('downloadLocked') else 0, new_name))
        if 'topupLimit' in d:
            try:
                tl = money(d.get('topupLimit'))
            except (TypeError, ValueError):
                return jsonify({'error': 'Top-up limit must be a number (0 for no limit).'}), 400
            c.execute('UPDATE users SET topup_limit = ? WHERE name = ?', (max(tl, 0), new_name))
        c.commit()
    log_activity(u['name'], u['role'], 'account_edit', name + ' -> ' + new_name)
    return jsonify({'ok': True, 'name': new_name})

@app.route('/api/admin/downloads/<did>/tier', methods=['POST'])
def set_download_tier(did):
    u, err = need('admin')
    if err:
        return err
    try:
        tier = max(0, int(body().get('tier') or 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Tier must be a whole number (0 = always open).'}), 400
    with tx() as c:
        c.execute('UPDATE downloads SET tier = ? WHERE id = ?', (tier, did))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/admin/topup-step', methods=['POST'])
def set_topup_step():
    u, err = need('admin')
    if err:
        return err
    try:
        step = money(body().get('step'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid amount.'}), 400
    if step <= 0:
        return jsonify({'error': 'The top-up amount per unlock must be more than zero.'}), 400
    set_setting('topup_unlock_step', step)
    return jsonify({'ok': True})

@app.route('/api/admin/accounts')
def admin_accounts():
    u, err = need('admin')
    if err:
        return err
    name = (request.args.get('name') or '').strip()
    with tx() as c:
        if name:
            acct = c.execute('SELECT name, role, parent, coins, email, sub_limit, download_locked, topup_limit FROM users WHERE name = ?', (name,)).fetchone()
            if not acct:
                return jsonify({'error': 'Account not found.'}), 404
            acct = dict(acct)
            if acct['parent'] and acct['role'] == 'reseller':
                acct['role'] = 'subreseller'
            txs = [dict(r) for r in c.execute(
                'SELECT id, time, kind, amount, product, duration, qty, counterparty, admin_share, margin, balance, note '
                'FROM transactions WHERE user = ? ORDER BY time DESC LIMIT 300', (name,))]
            subs = [r['name'] for r in c.execute('SELECT name FROM users WHERE parent = ? ORDER BY name', (name,))]
            used = c.execute("SELECT COALESCE(SUM(amount),0) FROM topup_requests WHERE user = ? AND status IN ('pending','approved')",
                             (name,)).fetchone()[0]
            return jsonify({'account': dict(acct), 'topup_used': money(used), 'transactions': txs, 'subs': subs,
                            'prices': price_map(c, name)})
        rows = [dict(r) for r in c.execute('SELECT name, role, parent, coins, email, sub_limit, download_locked, topup_limit FROM users ORDER BY role, name')]
        for r in rows:
            if r['parent'] and r['role'] == 'reseller':
                r['role'] = 'subreseller'
        for r in rows:
            r['subs'] = sum(1 for x in rows if x['parent'] == r['name'])
    return jsonify({'accounts': rows})

threading.Thread(target=backup_scheduler, daemon=True).start()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', '5000')), debug=os.environ.get('FLASK_DEBUG') == '1')
