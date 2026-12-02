(function(root){
  "use strict";

  function workerMain(){
    let python, solve, replay;
    function resource(bytes,type){
      return URL.createObjectURL(new Blob([bytes],{type}));
    }
    async function initialize({wasm,stdlib,lock,files}){
      // All runtime files are supplied as bytes or local blobs.
      const wasmURL=resource(wasm,"application/wasm");
      const stdLibURL=resource(stdlib,"application/zip");
      const lockFileURL=resource(lock,"application/json");
      const indexURL="https://offline.invalid/";
      const fetchRuntime=self.fetch.bind(self);
      // Pyodide 0.27 starts fetching the WASM while it builds the Emscripten settings.
      self.fetch=(input,options)=>{
        const url=input instanceof Request ? input.url : String(input);
        return fetchRuntime(url===indexURL+"pyodide.asm.wasm"?wasmURL:input,options);
      };
      try {
        python=await loadPyodide({indexURL,stdLibURL,lockFileURL});
      } finally {
        self.fetch=fetchRuntime;
        URL.revokeObjectURL(wasmURL);URL.revokeObjectURL(stdLibURL);URL.revokeObjectURL(lockFileURL);
      }
      for(const [name,sources] of Object.entries(files)){
        const path="/"+name;
        python.FS.mkdirTree(path.slice(0,path.lastIndexOf("/")));
        python.FS.writeFile(path,sources);
      }
      python.runPython(`
import sys
import json
from dataclasses import asdict

sys.path.insert(0, "/src")
from scooters.pipeline import run_pipeline
from scooters.algorithms import ALGOS
from scooters.io import case_from_dict, from_official, official_benchmark, to_official
from scooters.routing import DistanceRouter
from scooters.simulate import simulate

def browser_solve(payload):
    case, algorithm, objective = json.loads(payload)
    result = run_pipeline(case, algorithm, 0, objective, "live")
    return json.dumps(asdict(result), allow_nan=False)

def browser_replay(payload):
    case, solution, objective = json.loads(payload)
    problem = case_from_dict(case, build_task_list=False)
    plan = from_official(solution)
    router = DistanceRouter(problem.graph, problem.deadline)
    by_distance = objective == "km"
    initial = router.plan_paths(problem, plan, frozenset(), by_distance=by_distance)
    replayed = simulate(problem, plan, "live", initial_paths=initial, router=router, by_distance=by_distance)
    result = to_official(plan, replayed.paths, problem.trucks)
    metrics = official_benchmark().evaluate(problem.case, result)
    return json.dumps(dict(solution=result, metrics=metrics, replans=replayed.replans), allow_nan=False)
`);
      solve=python.globals.get("browser_solve");
      replay=python.globals.get("browser_replay");
      return JSON.parse(python.runPython("json.dumps(list(ALGOS))"));
    }
    self.onmessage=async({data})=>{
      const {id,kind,payload}=data;
      try {
        const value=kind==="start" ? await initialize(payload) :
          JSON.parse((kind==="replay"?replay:solve)(JSON.stringify(payload)));
        self.postMessage({id,value});
      } catch(error) {
        self.postMessage({id,error:error.message});
      }
    };
  }

  const calls=new Map();
  let worker, ready, sequence=0;
  function request(kind,payload,transfer=[]){
    return new Promise((resolve,reject)=>{
      const id=++sequence;
      calls.set(id,{resolve,reject});
      worker.postMessage({id,kind,payload},transfer);
    });
  }
  function connect(){
    if(ready) return ready;
    const runtime=root.DispatchPythonRuntime;
    const url=URL.createObjectURL(new Blob([runtime.loader,"\n;(",workerMain.toString(),")();"],
      {type:"text/javascript"}));
    worker=new Worker(url);
    URL.revokeObjectURL(url);
    worker.onmessage=({data})=>{
      const call=calls.get(data.id);
      if(!call) return;
      calls.delete(data.id);
      if(data.error) call.reject(new Error(data.error));
      else call.resolve(data.value);
    };
    worker.onerror=event=>{
      for(const call of calls.values()) call.reject(new Error(event.message || "Python worker could not start."));
      calls.clear();
    };
    const decode=text=>Uint8Array.from(atob(text),character=>character.charCodeAt(0));
    const wasm=decode(runtime.wasm),stdlib=decode(runtime.stdlib);
    ready=request("start",{wasm,stdlib,lock:runtime.lock,files:root.DispatchPythonSources},
      [wasm.buffer,stdlib.buffer]);
    return ready;
  }

  root.DispatchPython={
    algorithms:connect,
    async solve(input,algorithm,objective){
      await connect();
      const result=await request("solve",[input,algorithm,objective]);
      if(result.status!=="ok") throw new Error(result.metrics.error);
      return result;
    },
    async replay(input,solution,objective){
      await connect();
      return request("replay",[input,solution,objective]);
    },
  };
})(globalThis);

