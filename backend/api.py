import json
import re
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import uuid4
from fastapi import APIRouter,HTTPException,UploadFile,Request,Query
from fastapi.responses import FileResponse,PlainTextResponse
from pydantic import BaseModel,Field
from .database import AUDIO,db,enqueue

router=APIRouter()
formats={"wav":"audio/wav","m4a":"audio/mp4","qta":"audio/mp4","mp4":"audio/mp4",
         "mp3":"audio/mpeg","aac":"audio/aac","flac":"audio/flac","ogg":"audio/ogg",
         "opus":"audio/ogg","webm":"audio/webm","caf":"audio/x-caf","mov":"video/quicktime"}
columns="id,title,created,kind,status,progress,error,attempts,filename"


@router.post("/upload",status_code=202)
@router.post("/asr",status_code=202)
def upload(file:UploadFile,request:Request):
    filename=Path(file.filename or "audio").name[:250]
    if filename.split(".")[-1].lower() not in formats:
        raise HTTPException(415,"请选择支持的音频文件")
    if not file.size or file.size>500*1024**2:
        raise HTTPException(413,"录音不能为空或超过 500 MiB")
    key=uuid4().hex
    with (AUDIO/key).open("xb") as dest:
        while chunk:=file.file.read(1024*1024):
            dest.write(chunk)
    return enqueue(Path(filename).stem,"asr" if request.url.path.endswith("/asr") else "audio",filename,key=key)


class TextInput(BaseModel):
    text:str=Field(min_length=1,max_length=30000)
    title:str=Field(default="文本分析",max_length=120)


@router.post("/analyze",status_code=202)
def analyze(data:TextInput):
    if not data.text.strip():
        raise HTTPException(422,"文本为空")
    rows=[{"segment_id":f"S{i//500+1:05}","text":data.text[i:i+500]} for i in range(0,len(data.text),500)]
    return enqueue(data.title,"text",rows=rows)


@router.get("/records")
def records(q:str=Query("",max_length=120),day:date|None=None,offset:int=Query(0,ge=0)):
    clause=" WHERE (instr(lower(title),lower(?)) OR instr(lower(body),lower(?)) OR instr(lower(summary),lower(?)))"
    args=[q,q,q]
    if day:
        clause+=" AND substr(created,1,10)=?"
        args.append(day.isoformat())
    with db() as c:
        rows=c.execute(f"SELECT {columns} FROM records"+clause+" ORDER BY rowid DESC LIMIT 21 OFFSET ?",(*args,offset)).fetchall()
        return {"records":[dict(r) for r in rows[:20]],"more":len(rows)>20}


def record(key):
    with db() as c:
        row=c.execute(f"SELECT {columns},transcript,summary FROM records WHERE id=?",(key,)).fetchone()
        if not row:
            raise HTTPException(404,"记录不存在")
        d=dict(row)
        for k in ("transcript","summary"):
            d[k]=json.loads(d[k])
        d["todos"]=[dict(t) for t in c.execute("SELECT * FROM todos WHERE record=? AND state!='deleted'",(key,))]
        return d


@router.get("/jobs/{key}")
def job(key:str):
    return record(key)


@router.post("/jobs/{key}/retry")
def retry(key:str):
    with db() as c:
        if not c.execute("UPDATE records SET status='queued',progress=0,error=NULL WHERE id=? AND status='failed'",(key,)).rowcount:
            raise HTTPException(409,"只能重试失败的任务")
    return {"id":key,"status":"queued"}


@router.get("/audio/{key}")
def audio(key:str,original:bool=False):
    d=record(key)
    if not d['filename']:
        raise HTTPException(404)
    preview=AUDIO/(d['id']+".mp3")
    if preview.exists() and not original:
        return FileResponse(preview,media_type="audio/mpeg")
    ext=d["filename"].split(".")[-1].lower()
    return FileResponse(AUDIO/d['id'],media_type=formats[ext],filename=d["filename"] if original else None)


@router.get("/todos")
def todos():
    with db() as c:
        return [dict(t) for t in c.execute("""SELECT todos.*,title FROM todos JOIN records ON records.id=todos.record
            WHERE state!='deleted' ORDER BY todos.id DESC""")]


class Change(BaseModel):
    text:str=Field(min_length=1,max_length=2000)
    owner:str=Field(default="",max_length=120)
    due:str=Field(default="",max_length=120)
    state:Literal["candidate","confirmed","done"]


@router.put("/todos/{number}")
def change(number:int,t:Change):
    if not t.text.strip():
        raise HTTPException(422,"待办不能为空")
    with db() as c:
        old=c.execute("SELECT state FROM todos WHERE id=? AND state!='deleted'",(number,)).fetchone()
        if not old:
            raise HTTPException(404)
        if old[0]=="candidate" and t.state=="done":
            raise HTTPException(409,"请先确认待办")
        c.execute("UPDATE todos SET text=?,owner=?,due=?,state=? WHERE id=?",(t.text.strip(),t.owner,t.due,t.state,number))
    return {"ok":True}


@router.delete("/todos/{number}")
def remove(number:int):
    with db() as c:
        if not c.execute("UPDATE todos SET state='deleted' WHERE id=? AND state!='deleted'",(number,)).rowcount:
            raise HTTPException(404)
    return {"ok":True}


def stamp(ms):
    seconds=ms//1000
    return f"{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}"


@router.get("/export/{key}")
def export(key:str):
    d=record(key)
    def esc(s):
        return re.sub(r'([\\\[\]<>!*_`#|])',r'\\\1',(s or '').replace('\n',' '))
    lines=["# "+esc(d['title']),d['created'],"## AI 摘要"]
    for s in d['summary']:
        lines.append(f"- {esc(s['text'])} （{', '.join(s['sources'])}）")
    lines+=["","## 待办"]
    for t in d["todos"]:
        label={"candidate":"待确认","confirmed":"已确认","done":"已完成"}[t["state"]]
        lines.append(f"- [{label}] {esc(t['text'])} {esc(t['owner'])} {esc(t['due'])} （{t['source']}）")
    lines+=["","## 原文"]
    for r in d["transcript"]:
        times=stamp(r["start_ms"])+"–"+stamp(r["end_ms"]) if "start_ms" in r else ""
        lines.append(f"\n{r['segment_id']} {times}  \n{esc(r['text'])}")
    return PlainTextResponse("\n".join(lines),media_type="text/markdown",headers={"Content-Disposition":f'attachment; filename="{d["id"]}.md"'})
