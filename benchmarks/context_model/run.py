from __future__ import annotations
import argparse, ctypes, ctypes.wintypes as wt, datetime, hashlib, importlib.metadata, json, math, os, platform, subprocess, sys, time
from pathlib import Path
import evalcore
from workspace import configure_workspace, workspace_root
from gpu_memory import GpuMemorySampler

OUTROOT=workspace_root()/"runs"
MANIFEST=Path(__file__).resolve().parent/"manifest.json"

def mem_info():
 class MEMORYSTATUSEX(ctypes.Structure):
  _fields_=[("dwLength",wt.DWORD),("dwMemoryLoad",wt.DWORD),("ullTotalPhys",ctypes.c_ulonglong),("ullAvailPhys",ctypes.c_ulonglong),("ullTotalPageFile",ctypes.c_ulonglong),("ullAvailPageFile",ctypes.c_ulonglong),("ullTotalVirtual",ctypes.c_ulonglong),("ullAvailVirtual",ctypes.c_ulonglong),("ullAvailExtendedVirtual",ctypes.c_ulonglong)]
 x=MEMORYSTATUSEX(); x.dwLength=ctypes.sizeof(x); k=ctypes.WinDLL("kernel32",use_last_error=True); k.GlobalMemoryStatusEx.argtypes=[ctypes.POINTER(MEMORYSTATUSEX)]; k.GlobalMemoryStatusEx.restype=wt.BOOL
 if not k.GlobalMemoryStatusEx(ctypes.byref(x)): raise ctypes.WinError(ctypes.get_last_error())
 return {"total_physical_bytes":int(x.ullTotalPhys),"available_physical_bytes":int(x.ullAvailPhys),"load_percent":int(x.dwMemoryLoad)}

def peak_working_set():
 class PMCEX(ctypes.Structure):
  _fields_=[("cb",wt.DWORD),("PageFaultCount",wt.DWORD),("PeakWorkingSetSize",ctypes.c_size_t),("WorkingSetSize",ctypes.c_size_t),("QuotaPeakPagedPoolUsage",ctypes.c_size_t),("QuotaPagedPoolUsage",ctypes.c_size_t),("QuotaPeakNonPagedPoolUsage",ctypes.c_size_t),("QuotaNonPagedPoolUsage",ctypes.c_size_t),("PagefileUsage",ctypes.c_size_t),("PeakPagefileUsage",ctypes.c_size_t)]
 ps=ctypes.WinDLL("psapi",use_last_error=True); k=ctypes.WinDLL("kernel32",use_last_error=True); k.GetCurrentProcess.restype=wt.HANDLE
 ps.GetProcessMemoryInfo.argtypes=[wt.HANDLE,ctypes.POINTER(PMCEX),wt.DWORD]; ps.GetProcessMemoryInfo.restype=wt.BOOL
 x=PMCEX(); x.cb=ctypes.sizeof(x)
 if not ps.GetProcessMemoryInfo(k.GetCurrentProcess(),ctypes.byref(x),x.cb): raise ctypes.WinError(ctypes.get_last_error())
 return {"peak_working_set_bytes":int(x.PeakWorkingSetSize),"peak_working_set_mb":x.PeakWorkingSetSize/1048576,"peak_pagefile_bytes":int(x.PeakPagefileUsage)}

def head():
 repo=Path(__file__).resolve().parents[2]
 return subprocess.run(["git","rev-parse","HEAD"],cwd=repo,check=True,capture_output=True,text=True).stdout.strip()
def package_versions():
 result={}
 for package in ("onnxruntime","onnxruntime-genai","onnxruntime-ep-webgpu","numpy","tokenizers"):
  try: result[package]=importlib.metadata.version(package)
  except importlib.metadata.PackageNotFoundError: result[package]=None
 return result
def manifest_entries(model):
  data=json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
  return [x for x in data.get("files",[]) if x.get("model")==model]
def verify_model_files(model):
  entries=manifest_entries(model)
  if not entries: raise RuntimeError(f"manifest has no files for {model}")
  base=(workspace_root()/"models"/model).resolve()
  for entry in entries:
   path=(base/entry["relative_path"]).resolve()
   if not path.is_relative_to(base) or not path.is_file():
    raise RuntimeError(f"model file is missing or outside the model directory: {entry['relative_path']}")
   if path.stat().st_size!=entry["size"]:
    raise RuntimeError(f"model file size mismatch: {entry['relative_path']}")
   digest=hashlib.sha256(path.read_bytes()).hexdigest()
   if digest!=entry["sha256"]:
    raise RuntimeError(f"model file SHA-256 mismatch: {entry['relative_path']}")
def session_providers(adapter):
 result={}
 for name in ("sess","session","embed","decoder"):
  session=getattr(adapter,name,None)
  if session is not None and hasattr(session,"get_providers"):
   result[name]=session.get_providers()
 return result
def parse_args():
 p=argparse.ArgumentParser()
 p.add_argument("--workspace")
 p.add_argument("--model",required=True,choices=evalcore.ARMS); p.add_argument("--split",required=True,choices=("dev","test","both")); p.add_argument("--route",choices=("onnxruntime","genai")); p.add_argument("--ep",choices=("cpu","webgpu"),default="cpu"); p.add_argument("--out",required=True); p.add_argument("--limit",type=int); p.add_argument("--ids")
 return p.parse_args()
def main():
 a=parse_args()
 configure_workspace(a.workspace)
 OUTROOT=workspace_root()/"runs"
 if a.split in ("test","both") and os.environ.get("CONTEXT_EVAL_ALLOW_TEST")!="1":
  raise SystemExit("TEST scoring refused: set CONTEXT_EVAL_ALLOW_TEST=1 only after the threshold freeze")
 if a.limit is not None and a.limit<1: raise SystemExit("--limit must be positive")
 model=evalcore.ARM_MODEL.get(a.model,a.model)
 verify_model_files(model)
 route=a.route or ("onnxruntime" if a.model=="phi4mini-ort" else evalcore.DEFAULT_ROUTE[model])
 if a.ep=="webgpu" and route!="onnxruntime": raise SystemExit("WebGPU requires --route onnxruntime")
 run_id=Path(a.out).name; out=Path(a.out)
 if not out.is_absolute(): out=OUTROOT/out
 out.mkdir(parents=True,exist_ok=True)
 rows=evalcore.load_corpus(); started=datetime.datetime.now(datetime.timezone.utc).isoformat()
 ep_info=evalcore.configure_execution_provider(a.ep)
 meta={"run_id":run_id,"model":model,"model_arm":run_id.removeprefix(f"{a.split}-"),"route":route,"execution_provider":a.ep,"ep_devices":ep_info["devices"],"available_providers":evalcore.load_onnxruntime().get_available_providers(),"split":a.split,"prompt_version":evalcore.PROMPT_VERSION,"corpus_sha256":evalcore.CORPUS_SHA256,"repo_head":head(),"packages":package_versions(),"model_manifest_entries":manifest_entries(model),"cpu":platform.processor(),"logical_cpu_count":os.cpu_count(),"ram":mem_info(),"os":platform.platform(),"thread_settings":{"OMP_NUM_THREADS":os.environ.get("OMP_NUM_THREADS"),"ORT_INTRA_OP_NUM_THREADS":os.environ.get("ORT_INTRA_OP_NUM_THREADS"),"default_ort_intra_op":"runtime default"},"started_at":started,"ended_at":None,"peak_working_set":None}
 (out/"metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
 output=out/"results.jsonl"; skipped=out/"skipped.jsonl"
 done=set()
 if output.exists():
  with output.open(encoding="utf-8") as f:
   for line in f:
    if line.strip():
     try: done.add(json.loads(line)["item_id"])
     except (json.JSONDecodeError,KeyError): continue
 already_skipped=set()
 if skipped.exists():
  with skipped.open(encoding="utf-8") as f:
   for line in f:
    if line.strip():
     try: already_skipped.add(json.loads(line)["item_id"])
     except (json.JSONDecodeError,KeyError): continue
 selected=[r for r in rows if a.split=="both" or r["split"]==a.split]
 # Record every frozen example excluded from DEV, even when --limit excludes its row.
 if a.split in ("dev","both"):
  for r in rows:
   if r["split"]=="dev" and r["id"] in evalcore.FEW_SHOT and r["id"] not in already_skipped:
    with skipped.open("a",encoding="utf-8") as f: f.write(json.dumps({"run_id":run_id,"model":a.model,"route":route,"item_id":r["id"],"split":"dev","skipped":"few-shot example"},ensure_ascii=False)+"\n")
    already_skipped.add(r["id"])
 if a.ids:
  requested=set(a.ids.split(",")); selected=[r for r in selected if r["id"] in requested]
 # 3-item verification limit applies to scored non-few-shot rows, not skipped examples.
 if a.limit is not None:
  selected=[r for r in selected if r["id"] not in evalcore.FEW_SHOT][:a.limit]
 to_score=[]
 for r in selected:
  if r["id"] in evalcore.FEW_SHOT:
   if r["id"] not in already_skipped:
    with skipped.open("a",encoding="utf-8") as f: f.write(json.dumps({"run_id":run_id,"model":a.model,"route":route,"item_id":r["id"],"split":r["split"],"skipped":"few-shot example"},ensure_ascii=False)+"\n")
   continue
  if r["id"] not in done: to_score.append(r)
 adapter=None; adapter_error=None; sampler=GpuMemorySampler().start() if a.ep=="webgpu" else None
 try:
  try: adapter=evalcore.make_adapter(a.model,route)
  except Exception as ex: adapter_error=ex
  if adapter is not None:
   if sampler is not None: sampler.begin_process()
   meta["session_providers"]=session_providers(adapter)
  for row in to_score:
   item={"run_id":run_id,"model":a.model,"route":route,"item_id":row["id"],"split":row["split"],"category":row["category"],"label":row["label"],"underdetermined":row["underdetermined"],"p_censor":None,"logit_yes":None,"logit_no":None,"yes_id":None,"no_id":None,"mass_yn":None,"top1":None,"n_prompt_tokens":None,"latency_s":None,"error":None}
   start=time.perf_counter()
   try:
    if adapter_error is not None: raise adapter_error
    scored=adapter.score(evalcore.build_messages(row,rows)); item.update(scored); item["p_censor"]=1.0/(1.0+math.exp(max(-700,min(700,scored["logit_no"]-scored["logit_yes"]))));
   except Exception as ex: item["error"]=f"{type(ex).__name__}: {ex}"
   item["latency_s"]=time.perf_counter()-start
   with output.open("a",encoding="utf-8") as f: f.write(json.dumps(item,ensure_ascii=False,allow_nan=False)+"\n")
   done.add(row["id"])
 finally:
  try: meta["peak_working_set"]=peak_working_set()
  except Exception as ex: meta["peak_working_set_error"]=f"{type(ex).__name__}: {ex}"
  if sampler is not None: meta["gpu_memory"]=sampler.finish()
  meta["ended_at"]=datetime.datetime.now(datetime.timezone.utc).isoformat(); meta["completed_item_count"]=len(done); meta["skipped_few_shot_ids"]=sorted(already_skipped|({r["id"] for r in selected}&evalcore.FEW_SHOT)); meta["error_item_count"]=sum(1 for line in output.read_text(encoding="utf-8").splitlines() if line.strip() and json.loads(line).get("error")) if output.exists() else 0
  (out/"metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
 return 0
if __name__=="__main__": raise SystemExit(main())
