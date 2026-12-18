import hashlib
import secrets
import time
from collections import deque
from pathlib import Path
import os
from threading import Lock
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from .database import db

router=APIRouter()
attempts=deque()
lock=Lock()


def derive(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),600000).hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def require(request:Request):
    key=digest(request.cookies.get("pma_memory",""))
    with db() as c:
        if not c.execute("SELECT 1 FROM sessions WHERE hash=? AND expires>?",(key,time.time())).fetchone():
            raise HTTPException(401,"请登录")
    return key


class Login(BaseModel):
    password:str=Field(min_length=1,max_length=256)


@router.post("/login")
def login(data:Login,response:Response):
    now=time.time()
    with lock:
        while attempts and attempts[0]<now-60:
            attempts.popleft()
        if len(attempts)>=8:
            raise HTTPException(429,"请一分钟后重试")
        attempts.append(now)
    salt,expected=Path(os.environ["PMA_AUTH"]).read_text().strip().split(":")
    if not secrets.compare_digest(derive(data.password,salt),expected):
        raise HTTPException(401,"口令错误")
    token=secrets.token_urlsafe(32)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        c.execute("INSERT INTO sessions VALUES (?,?)",(digest(token),now+43200))
    response.delete_cookie("pma",path="/")
    response.set_cookie("pma_memory",token,path="/memory/",max_age=43200,httponly=True,samesite="strict",
                        secure=os.getenv("PMA_HTTPS")=="1")
    return {"ok":True}


@router.post("/logout")
def logout(request:Request,response:Response):
    key=require(request)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE hash=?",(key,))
    response.delete_cookie("pma_memory",path="/memory/")
    response.delete_cookie("pma",path="/")
    return {"ok":True}
