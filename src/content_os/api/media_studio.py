"""Opt-in local media studio; no public media paths or publishing."""

import os
import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict

from content_os.api.social_approvals import Token
from content_os.media import MediaStudio
from content_os.persistence.database import get_engine
from content_os.social.assets import AssetVault

router = APIRouter(prefix="/studio", tags=["local studio"])


class RenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str
    brief: dict
    package: dict
    script_id: str


class FinalReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewed_digest: str


def studio() -> MediaStudio:
    root = os.environ.get("MHA_STUDIO_VAULT")
    if not root:
        raise HTTPException(503, "Local studio not configured")
    return MediaStudio(AssetVault(get_engine(), Path(root)))


def execute(operation, *args):
    try:
        return operation(*args)
    except PermissionError as exc:
        raise HTTPException(403, "Review or access denied") from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(422, "Invalid media input") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Local rendering unavailable") from exc


@router.post("/render")
def render(request: RenderRequest, token: Token) -> dict:
    return execute(
        studio().render, token, request.revision, request.brief,
        request.package, request.script_id,
    )


@router.get("/renders/{identifier}/review")
def review(identifier: str, token: Token) -> Response:
    _, data = execute(studio().review, token, identifier)
    return Response(data, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.post("/renders/{identifier}/approve")
def approve(identifier: str, request: FinalReview, token: Token) -> dict:
    return {"approval_id": execute(
        studio().approve, token, identifier, request.reviewed_digest,
    )}


@router.get("/renders/{identifier}/download")
def download(identifier: str, approval_id: str, token: Token) -> Response:
    data = execute(studio().download, token, identifier, approval_id)
    return Response(data, media_type="video/mp4", headers={
        "Cache-Control": "no-store",
        "Content-Disposition": 'attachment; filename="mha-vertical.mp4"',
    })


@router.get("/renders/{identifier}/campaign")
def campaign_download(identifier: str, approval_id: str, token: Token) -> Response:
    data = execute(studio().download_campaign, token, identifier, approval_id)
    return Response(data, media_type="application/zip", headers={
        "Cache-Control": "no-store",
        "Content-Disposition": 'attachment; filename="mha-campaign.zip"',
    })


@router.get("", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(PAGE, headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'"
        ),
    })


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MHA Studio</title>
<style>
*{box-sizing:border-box}body{background:#f4f6f8;color:#0b2d4d;font:16px system-ui;margin:0}
main{max-width:780px;margin:auto;padding:20px}header{background:#061b30;color:white;padding:24px}
section{background:white;border-radius:12px;padding:20px;margin:16px 0}
input,textarea,button{width:100%;padding:12px;margin:8px 0;font:inherit}
button{background:#0b2d4d;color:white;border:0;border-radius:8px;cursor:pointer}
textarea{min-height:200px}video{width:100%;max-height:60vh}pre{white-space:pre-wrap}
small{color:#555}button:disabled{opacity:.5}
</style>
<header><strong>MHA CONTENT GENERATOR STUDIO</strong><p>Private offline media review</p></header>
<main><section><label>Reviewer token<input id="token" type="password"
autocomplete="off"></label><small>Token remains in this page, never stored.</small></section>
<section><h2>1. Approved campaign</h2>
<label>Registered request JSON (revision, brief, package, script_id)
<textarea id="request"></textarea></label>
<button id="render">Render private draft</button></section>
<section><h2>2. Review exact video</h2><video id="player" controls></video>
<pre id="manifest"></pre><button id="approve" disabled>Approve exact rendered bytes</button>
</section><section><h2>3. Download</h2>
<button id="download" disabled>Download approved MP4</button>
<button id="zip" disabled>Download approved campaign ZIP</button>
<p>Publishing disabled. Educational only; no medical advice.</p></section>
<pre id="status" role="status"></pre></main>
<script>
const el=id=>document.getElementById(id);
let result=null, approval=null, previewUrl=null;
async function call(path,method='GET',body=null){
 const options={method,headers:{Authorization:'Bearer '+el('token').value}};
 if(body!==null){options.headers['Content-Type']='application/json';
 options.body=JSON.stringify(body);}
 const response=await fetch('/api/v1/studio'+path,options);
 if(!response.ok)throw Error('Request denied or failed: '+response.status);
 return response;
}
function run(fn){return async()=>{try{el('status').textContent='Working locally';
 await fn();el('status').textContent='Complete';}
 catch(e){el('status').textContent=e.message;}};}
el('render').onclick=run(async()=>{
 result=null;approval=null;el('approve').disabled=true;el('download').disabled=true;el('zip').disabled=true;
 if(previewUrl)URL.revokeObjectURL(previewUrl);
 el('player').removeAttribute('src');el('manifest').textContent='';
 result=await(await call('/render','POST',JSON.parse(el('request').value))).json();
 const bytes=await(await call('/renders/'+result.render_id+'/review')).blob();
 previewUrl=URL.createObjectURL(bytes);el('player').src=previewUrl;
 el('manifest').textContent=JSON.stringify(result.manifest,null,2);
 el('approve').disabled=false;
});
el('approve').onclick=run(async()=>{
 if(!result||!confirm('Confirm you reviewed the entire video and exact manifest.'))return;
 approval=await(await call('/renders/'+result.render_id+'/approve','POST',
 {reviewed_digest:result.manifest.asset.digest})).json();
 el('download').disabled=false;
 el('zip').disabled=result.manifest.renderer!=='ffmpeg-multiscene-v1';
});
el('download').onclick=run(async()=>{
 const bytes=await(await call('/renders/'+result.render_id+'/download?approval_id='+
 encodeURIComponent(approval.approval_id))).blob();
 const url=URL.createObjectURL(bytes);const a=document.createElement('a');
 a.href=url;a.download='mha-vertical.mp4';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
el('zip').onclick=run(async()=>{
 const bytes=await(await call('/renders/'+result.render_id+'/campaign?approval_id='+
 encodeURIComponent(approval.approval_id))).blob();
 const url=URL.createObjectURL(bytes);const a=document.createElement('a');
 a.href=url;a.download='mha-campaign.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
</script></html>"""
