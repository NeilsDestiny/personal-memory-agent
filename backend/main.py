import ipaddress
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI,Depends,Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from . import auth,api,database

@asynccontextmanager
async def lifespan(app):
    database.init()
    yield

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
allowed=[ipaddress.ip_network(net) for net in os.getenv("PMA_NET","127.0.0.1/32").split(",")]

@app.middleware("http")
async def protect(req:Request,call_next):
    if not any(ipaddress.ip_address(req.client.host) in net for net in allowed):
        return JSONResponse({},403)
    if req.method not in ("GET","HEAD"):
        if req.headers.get("x-pma")!="1":
            return JSONResponse({"detail":"需要 X-PMA 请求头"},403)
        size=req.headers.get("content-length","0" if "transfer-encoding" not in req.headers else "")
        limit=501*1024**2 if req.url.path in ("/api/upload","/api/asr") else 256*1024
        if not size.isdigit() or len(size)>12 or int(size)>limit:
            return JSONResponse({"detail":"请求过大或缺少长度"},413)
    res=await call_next(req)
    res.headers["Cache-Control"]="no-store"
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["Content-Security-Policy"]="default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    return res

app.include_router(auth.router,prefix="/api")
app.include_router(api.router,prefix="/api",dependencies=[Depends(auth.require)])
app.mount("/",StaticFiles(directory=database.ROOT/"frontend",html=True))
