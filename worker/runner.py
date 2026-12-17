"""Single systemd worker. Never pass transcript content or client paths to a shell."""
import json
import os
import re
import subprocess
import time
import traceback
from pathlib import Path
import p1
from backend.database import AUDIO,ROOT,claim,db,init


def dump(value):
    return json.dumps(value,ensure_ascii=False)


def transcribe(audio):
    proc=subprocess.run(["sh","run-asr.sh",str(audio)],cwd=ROOT,check=True,capture_output=True,text=True)
    out=Path(proc.stdout.splitlines()[0].removeprefix("Output: "))
    with (out/"transcript.jsonl").open() as f:
        return [json.loads(line) for line in f]


def playback(audio):
    # A first-track copy for QuickTime and other inconsistent browser formats.
    preview=audio.with_suffix(".mp3")
    if preview.is_file():
        return
    part=audio.with_suffix(".part")
    with part.open("wb") as dest:
        subprocess.run(["sudo","-n","docker","run","--pull=never","--rm","--network","none",
            "--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
            "--cpus","2","--memory","512m","--user",f"{os.getuid()}:{os.getgid()}",
            "-v",f"{audio}:/audio:ro","--entrypoint","ffmpeg","personal-memory-asr:p0",
            "-v","error","-protocol_whitelist","file,pipe","-i","/audio","-map","0:a:0",
            "-ac","1","-b:a","96k","-f","mp3","pipe:1"],stdout=dest,stderr=subprocess.PIPE,check=True)
    part.rename(preview)


def batches(rows):
    group={}
    for row in rows:
        text=row["text"]
        for start in range(0,len(text),650):
            key=row["segment_id"]
            piece=text[start:start+650]
            if group and (key in group or len(dump(group).encode())+len(piece.encode())>2400 or len(group)>=30):
                yield group
                group={}
            group[key]=piece
    if group:
        yield group


def candidates(group,ids):
    # Recover explicit actions missed by the model, retaining verbatim evidence.
    explicit=[k for k,v in group.items() if re.search(r"需要(使用|检查|关注|提交|跟进|确认|整理|完成|核实|安排)|负责(提交|整理|跟进|确认|检查)",v)]
    for k in list(dict.fromkeys(ids[:5]+explicit))[:5]:
        if k not in group:
            continue
        for clause in re.split(r"[。！？；\n]",group[k]):
            if re.search("希望|愿望|打算|计划|取消|不用|无需|不需要|暂不|不必|只需要|不再|不要",clause):
                continue
            if re.search(r"需要(?![零〇一二三四五六七八九十百千万\d])|负责|务必|请|必须|应当|安排|保证|承诺|提交|跟进",clause):
                yield k,clause.split("另外",1)[0].strip() if "另外" in clause[1:] else clause.strip()
                break


def number_tokens(s):
    return re.findall(r"[零〇一二两三四五六七八九十百千万亿\d]+(?:[.点][零〇一二三四五六七八九\d]+)?(?:毫秒|毫米|秒|天|小时|%|分钟|元|GB|MB)?",s,re.I)


def process(job):
    key=job['id']
    if not re.fullmatch('[a-f0-9]{32}',key):
        raise ValueError("invalid record id")
    audio=AUDIO/key
    rows=json.loads(job["transcript"])
    if not rows and job["kind"]!="text":
        rows=transcribe(audio)
        with db() as c:
            c.execute("UPDATE records SET transcript=?,body=?,progress=40 WHERE id=?",
                      (dump(rows),"\n".join(r["text"] for r in rows),key))
    if job['filename'] and job['filename'].lower().split('.')[-1] not in ('mp3','wav','m4a'):
        playback(audio)
    summaries,raw,todos=[],[],{}
    if job["kind"]!="asr":
        groups=list(batches(rows))
        for i,group in enumerate(groups):
            with db() as c:
                c.execute("UPDATE records SET status='analyzing',progress=? WHERE id=?",(45+int(54*i/len(groups)),key))
            result=p1.run(group,"p2",threads=3)["result"]
            raw.append(result)
            sources=list(dict.fromkeys(k for k in result['sources'] if k in group))
            note=result["summary"].strip()
            evidence=" ".join(group[k] for k in sources)
            if not note or not sources or any(n not in number_tokens(evidence) for n in number_tokens(note)):
                sources=list(group)[:2]
                note="原文摘录 · "+" / ".join(group[k][:100] for k in sources)
            summaries.append(dict(text=note,sources=sources))
            todos.update(candidates(group,result["todos"]))
    with db() as c:
        c.executemany("INSERT INTO todos(record,source,text) VALUES(?,?,?)",[(key,k,v) for k,v in todos.items()])
        c.execute("UPDATE records SET status='done',progress=100,summary=?,raw=? WHERE id=?",
                  (dump(summaries),dump(raw),key))


def main():
    init()
    with db() as c:
        c.execute("UPDATE records SET status='queued',progress=0 WHERE status IN ('running','analyzing')")
    while True:
        job=claim()
        if not job:
            time.sleep(2)
            continue
        try:
            process(job)
        except Exception as exc:
            print(job['id'],type(exc).__name__,traceback.extract_tb(exc.__traceback__)[-1].name,flush=True)
            with db() as c:
                c.execute("""UPDATE records SET status='failed', error=CASE WHEN status='analyzing'
                    THEN '分析失败，原文已保留' ELSE '音频处理失败，请检查文件或重试' END WHERE id=?""",(job['id'],))


if __name__=="__main__":
    main()
