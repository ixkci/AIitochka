(function (root) {
  "use strict";
  const periods={morning:180,daytime:420,evening:300,night:540};
  const EPS=1e-9;

  function validate(input) {
    const ensure=(condition,message)=>{if(!condition) throw new Error(message);};
    const indexed=(items,name)=>{
      ensure(Array.isArray(items), "Expected a list for "+name+".");
      const byId=new Map();
      for (const item of items) {
        ensure(item && typeof item.id==="string" && item.id && !byId.has(item.id),"Duplicate or empty ID in "+name+".");
        byId.set(item.id,item);
      }
      return byId;
    };
    const positive=(n)=>Number.isFinite(n) && n>0;
    ensure(input?.version===2 && input.distance_model==="weighted_graph","A v2 benchmark JSON with a road network is required.");
    ensure(input.day_type==="weekday" && Object.hasOwn(periods,input.period) && positive(input.deadline_minutes) &&
      input.deadline_minutes<=periods[input.period],"Invalid period or deadline.");
    const nodes=indexed(input.nodes,"nodes"), edges=indexed(input.edges,"edges");
    const stations=indexed(input.stations,"stations"), trucks=indexed(input.trucks,"trucks");
    ensure(nodes.size>0 && trucks.size>=2 && trucks.size<=5,"A graph and 2 to 5 vans are required.");
    for (const e of edges.values()) {
      ensure(nodes.has(e.from) && nodes.has(e.to) && e.from!==e.to && positive(e.distance_km) &&
        Object.keys(e.travel_minutes || {}).length===4 &&
        Object.keys(periods).every(p=>positive(e.travel_minutes[p])),"Invalid road "+e.id+".");
    }
    let stock=0,target=0;
    for (const s of stations.values()) {
      ensure(nodes.has(s.node_id) && [s.available,s.target].every(n=>Number.isInteger(n) && n>=0),"Invalid scooter station "+s.id+".");
      stock+=s.available; target+=s.target;
    }
    ensure(stock===target && stock>=150 && stock<=200,"Total stock and total target must match and be between 150 and 200.");
    for (const t of trucks.values()) {
      ensure(nodes.has(t.start_node_id) && t.capacity===10 && t.initial_load===0,"Invalid van "+t.id+".");
    }
    ensure(Array.isArray(input.events),"Expected an events array.");
    for (const e of input.events) {
      ensure(e && positive(e.at_minute) && e.at_minute<input.deadline_minutes && Array.isArray(e.edge_ids) &&
        e.edge_ids.length>0 && new Set(e.edge_ids).size===e.edge_ids.length &&
        e.edge_ids.every(id=>edges.has(id)),"Invalid road closure.");
    }
    return {nodes,edges,stations,trucks,stock};
  }

  function createRouter(input, idx) {
    const from = new Map(input.nodes.map(n=>[n.id,[]]));
    for (const e of input.edges) from.get(e.from).push(e);
    const minutes = e=>e.travel_minutes[input.period];
    const located = input.nodes.every(n=>Number.isFinite(n.x_km) && Number.isFinite(n.y_km));
    const straight=(a,b)=>Math.hypot(a.x_km-b.x_km,a.y_km-b.y_km);
    // The minimum observed minutes per coordinate unit keeps h admissible, even with synthetic coordinates.
    const lowerBound = located ? input.edges.reduce((best,e)=>{
      const length=straight(idx.nodes.get(e.from),idx.nodes.get(e.to));
      return length>0 ? Math.min(best,minutes(e)/length) : best;
    },Infinity) : 0;
    const scale=Number.isFinite(lowerBound)?lowerBound:0;
    const closed=new Set(), cache=new Map();
    function path(start,goal) {
      const key=JSON.stringify([start,goal]);
      if (cache.has(key)) return cache.get(key);
      const h=id=>scale ? scale*straight(idx.nodes.get(id),idx.nodes.get(goal)) : 0;
      const records=new Map([[start,{time:0,km:0}]]);
      const open=new Set([start]);
      while (open.size) {
        let current=null, rank=Infinity, rankKm=Infinity;
        for (const id of open) {
          const r=records.get(id), score=r.time+h(id);
          if (score<rank || (score===rank && r.km<rankKm)) {current=id;rank=score;rankKm=r.km;}
        }
        open.delete(current);
        const r=records.get(current);
        if (current===goal) {
          const edges=[];
          for (let at=goal;at!==start;) {
            const edge=records.get(at).edge;
            edges.push(edge.id);at=edge.from;
          }
          const result={edges:edges.reverse(),time:r.time,km:r.km};
          cache.set(key,result);
          return result;
        }
        for (const e of from.get(current)) {
          if (closed.has(e.id)) continue;
          const next={time:r.time+minutes(e),km:r.km+e.distance_km,edge:e};
          const old=records.get(e.to);
          if (old && (old.time<next.time || (old.time===next.time && old.km<=next.km))) continue;
          records.set(e.to,next);open.add(e.to);
        }
      }
      cache.set(key,null);
      return null;
    }
    return {path,minutes,closed,block(ids){for(const id of ids) closed.add(id);cache.clear();}};
  }

  const algorithms={
    official_greedy:"Official greedy",
    nearest:"Nearest",
    hill_climber:"Hill climber",
    simulated_annealing:"Simulated annealing",
    genetic:"Genetic",
  };
  const idOrder=(a,b)=>a<b?-1:a>b?1:0;

  function nearestStops(input, router, vans, serviceRate) {
    const stations=input.stations.map(s=>({...s,delta:s.available-s.target}));
    const heads=vans.map(v=>({id:v.id,capacity:v.capacity,node:v.start_node_id,time:0,load:v.initial_load,stops:[]}));
    while (stations.some(s=>s.delta<0)) {
      const remaining=stations.reduce((sum,s)=>sum+Math.max(0,-s.delta),0) -
        heads.reduce((sum,h)=>sum+h.load,0);
      let selected;
      for (const head of [...heads].sort((a,b)=>a.time-b.time || idOrder(a.id,b.id))) {
        const choices=[];
        for (const station of stations) {
          const quantity=station.delta>0 ?
            Math.min(station.delta,head.capacity-head.load,Math.max(0,remaining)) : Math.min(-station.delta,head.load);
          if (!quantity) continue;
          const path=router.path(head.node,station.node_id);
          if(path) choices.push({station,quantity,path});
        }
        choices.sort((a,b)=>a.path.km-b.path.km || a.path.time-b.path.time || idOrder(a.station.id,b.station.id));
        if(choices.length) {selected={head,...choices[0]};break;}
      }
      if(!selected) break;
      const {head,station,quantity,path}=selected;
      const pickup=station.delta>0;
      head.stops.push({station_id:station.id,[pickup?"pickup":"drop"]:quantity});
      const change=pickup?quantity:-quantity;
      station.delta-=change;
      head.load+=change;
      head.node=station.node_id;
      head.time+=path.time+quantity*serviceRate;
    }
    return heads.map(head=>head.stops);
  }

  function searchJobs(seed, vans, idx, router, serviceRate, objective, algorithm, score, deadline) {
    const tasks=seed.flat(), count=tasks.length;
    const start=tasks.map((_,i)=>i);
    let state=43;
    const random=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/4294967296;};
    const pair=()=>{
      const a=Math.floor(random()*count), second=Math.floor(random()*(count-1));
      return [a,second>=a?second+1:second];
    };
    const swap=(order)=>{
      const [a,b]=pair();
      [order[a],order[b]]=[order[b],order[a]];
    };
    const move=order=>{
      const copy=order.slice(), [a,b]=pair(), action=Math.floor(random()*3);
      if(action===0) [copy[a],copy[b]]=[copy[b],copy[a]];
      else if(action===1) copy.splice(b,0,copy.splice(a,1)[0]);
      else {
        const lo=Math.min(a,b), hi=Math.max(a,b);
        copy.splice(lo,hi-lo+1,...copy.slice(lo,hi+1).reverse());
      }
      return copy;
    };
    const primary=objective==="makespan"?"finish":"km";
    const secondary=objective==="makespan"?"km":"finish";
    const compare=(a,b)=>Number(a.finish>deadline)-Number(b.finish>deadline) ||
      a[primary]-b[primary] || a[secondary]-b[secondary];
    const decode=order=>{
      const routes=vans.map(()=>[]), heads=vans.map(v=>({node:v.start_node_id,finish:0}));
      let fleetFinish=0;
      for (const task of order.map(i=>tasks[i])) {
        const from=idx.stations.get(task.source).node_id, to=idx.stations.get(task.destination).node_id;
        const direct=router.path(from,to);
        let best;
        for (const [i,head] of heads.entries()) {
          const approach=router.path(head.node,from);
          if(!approach || !direct) continue;
          const finish=head.finish+approach.time+direct.time+2*task.quantity*serviceRate;
          const choice={i,finish,km:approach.km+direct.km};
          const rank=objective==="makespan"?{...choice,finish:Math.max(fleetFinish,finish)}:choice;
          if(!best || compare(rank,best.rank)<0) best={choice,rank};
        }
        if(!best) return null;
        const {i,finish}=best.choice;
        routes[i].push(task);
        heads[i]={node:to,finish};
        fleetFinish=Math.max(fleetFinish,finish);
      }
      return routes;
    };
    const rank=order=>{
      const routes=decode(order);
      return {order,routes,metrics:routes?score(routes):{km:Infinity,finish:Infinity}};
    };
    const evaluate=order=>{
      const entry=rank(order);
      if(compare(entry.metrics,best.metrics)<0) best=entry;
      return entry;
    };
    const pmx=(first,second)=>{
      const [a,b]=pair(), left=Math.min(a,b), right=Math.max(a,b)+1;
      const child=second.slice(), mapping=new Map();
      for(let i=left;i<right;i++) {child[i]=first[i];mapping.set(first[i],second[i]);}
      for(let i=0;i<count;i++){
        if(i>=left && i<right) continue;
        while(mapping.has(child[i])) child[i]=mapping.get(child[i]);
      }
      return child;
    };
    let best={order:start,routes:seed,metrics:score(seed)};
    let current=evaluate(start), evaluations=1;
    const limit=500, sort=(a,b)=>compare(a.metrics,b.metrics);
    if(count<2) return best.routes;
    if(algorithm==="genetic"){
      let generation=[current], parents=[];
      const tournament=()=>{
        const picks=new Set();
        while(picks.size<3) picks.add(Math.floor(random()*parents.length));
        return [...picks].map(i=>parents[i]).sort(sort)[0].order;
      };
      for(;evaluations<limit;evaluations++){
        let candidate;
        if(!parents.length){
          candidate=start.slice();
          for(let i=count-1;i>0;i--){
            const j=Math.floor(random()*(i+1));
            [candidate[i],candidate[j]]=[candidate[j],candidate[i]];
          }
        } else {
          const first=tournament();
          candidate=random()<.9?pmx(first,tournament()):first.slice();
          if(random()<.2) swap(candidate);
        }
        generation.push(evaluate(candidate));
        if(generation.length===40){
          parents=generation;
          generation=[...parents].sort(sort).slice(0,2);
        }
      }
    } else {
      const temperature=.05*best.metrics[primary];
      let stale=0;
      for(;evaluations<limit;evaluations++){
        const restart=algorithm==="hill_climber" && stale>=count*5;
        let order;
        if(restart){
          order=best.order.slice();
          for(let i=0;i<Math.max(2,Math.floor(count/10));i++) swap(order);
        } else order=move(current.order);
        const candidate=evaluate(order), delta=sort(candidate,current);
        const heat=temperature*.001**(evaluations/limit);
        if(restart || delta<0 || (algorithm==="simulated_annealing" &&
          (delta===0 || (heat>0 && random()<Math.exp(-delta/heat))))){
          current=candidate;stale=0;
        } else stale++;
      }
    }
    return best.routes;
  }

  function makePlan(input, idx, router, improve=true, serviceRate=0) {
    const vans=[...input.trucks].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
    let jobs=vans.map(()=>[]);
    const stores=input.stations.map(s=>({...s,delta:s.available-s.target}));
    const pending=stores.filter(s=>s.delta<0).sort((a,b)=>a.delta-b.delta || (a.id<b.id?-1:1));
    const heads=vans.map(t=>({node:t.start_node_id,time:0}));
    for (const destination of pending) {
      while (destination.delta<0) {
        let best;
        for (const source of stores) {
          if (source.delta<=0) continue;
          const direct=router.path(source.node_id,destination.node_id);
          if (!direct) continue;
          for (const [i,head] of heads.entries()) {
            const approach=router.path(head.node,source.node_id);
            if (!approach) continue;
            const quantity=Math.min(source.delta,-destination.delta,vans[i].capacity);
            const time=head.time+approach.time+direct.time+2*quantity*serviceRate;
            const ratio=(approach.km+direct.km)/quantity;
            if (!best || time<best.time-EPS || (Math.abs(time-best.time)<EPS && ratio<best.ratio)) {
              best={i,quantity,time,ratio,source};
            }
          }
        }
        if (!best) break;
        jobs[best.i].push({source:best.source.id,destination:destination.id,quantity:best.quantity});
        heads[best.i]={node:destination.node_id,time:best.time};
        best.source.delta-=best.quantity;destination.delta+=best.quantity;
      }
    }
    const score=(plan)=>{
      let km=0, finish=0;
      for (const [i,route] of plan.entries()) {
        let node=vans[i].start_node_id, time=0;
        for (const job of route) {
          for (const stop of [job.source,job.destination]) {
            const there=idx.stations.get(stop).node_id, leg=router.path(node,there);
            if (!leg) return {km:Infinity,finish:Infinity};
            time+=leg.time;km+=leg.km;node=there;
          }
          time+=2*job.quantity*serviceRate;
        }
        finish=Math.max(finish,time);
      }
      return {km,finish};
    };
    const initial=score(jobs);
    if(typeof improve==="object"){
      const {algorithm,objective}=improve;
      if(!Object.hasOwn(algorithms,algorithm)) throw new Error("Unknown algorithm");
      const selected=algorithm==="official_greedy" || algorithm==="nearest" ? jobs :
        searchJobs(jobs,vans,idx,router,serviceRate,objective,algorithm,score,input.deadline_minutes);
      const routes=algorithm==="nearest" ? nearestStops(input,router,vans,serviceRate) :
        selected.map(route=>route.flatMap(job=>[
          {station_id:job.source,pickup:job.quantity},{station_id:job.destination,drop:job.quantity},
        ]));
      return {vans:vans.map((truck,i)=>({...truck,stops:routes[i]}))};
    }
    let current=initial, accepted=0;
    // Keep room for detours before the next period. If the seed already has
    // little slack, improvements must preserve whatever reserve it has left.
    const reserve=Math.max(0,Math.min(12,input.deadline_minutes-initial.finish));
    const better=(a,b)=>a.finish<=input.deadline_minutes-reserve+EPS &&
      (a.km<b.km-EPS || (Math.abs(a.km-b.km)<EPS && a.finish<b.finish-EPS));
    if (improve) for (let pass=0;pass<6;pass++) {
      let next=null, improved=current, tested=0;
      // Move one complete pickup/delivery job or swap two vans' full schedules.
      for (let i=0;i<jobs.length;i++) for (let j=i+1;j<jobs.length;j++) {
        const trial=jobs.slice();
        [trial[i],trial[j]]=[trial[j],trial[i]];
        const tracked=score(trial);
        if (better(tracked,improved)) {next=trial;improved=tracked;}
      }
      search: for (let i=0;i<jobs.length;i++) for (let j=0;j<jobs.length;j++) {
        for (let k=0;k<jobs[i].length;k++) for (let p=0;p<=jobs[j].length;p++) {
          if (i===j && (p===k || p===k+1)) continue;
          const trial=jobs.map(list=>list.slice());
          const [job]=trial[i].splice(k,1);
          trial[j].splice(i===j && p>k?p-1:p,0,job);
          const tracked=score(trial);
          if (better(tracked,improved)) {next=trial;improved=tracked;}
          if (++tested>=160) break search;
        }
      }
      if (!next) break;
      jobs=next;current=improved;accepted++;
    }
    return {accepted,initial,planned:current,vans:vans.map((t,i)=>({
      ...t,stops:jobs[i].flatMap(j=>[
        {station_id:j.source,pickup:j.quantity},{station_id:j.destination,drop:j.quantity},
      ]),
    }))};
  }

  function createSimulation(input, improve=true, serviceRate=0, preparedPlan=null) {
    if (!Number.isFinite(serviceRate) || serviceRate<0) throw new Error("Invalid service time.");
    const idx=validate(input);
    const router=createRouter(input,idx);
    const plan=preparedPlan || makePlan(input,idx,router,improve,serviceRate);
    const states=plan.vans.map(v=>({
      id:v.id,node:v.start_node_id,capacity:v.capacity,load:0,stops:v.stops,index:0,
      leg:[],entered:[],visits:[],route:null,distance:0,finished:null,traversal:null,lastTraversal:null,error:null,
      service:null,lastOperation:null,
    }));
    const stock=new Map(input.stations.map(s=>[s.id,s.available]));
    const events=[...input.events].sort((a,b)=>a.at_minute-b.at_minute);
    const log=[];
    let now=0, nextEvent=0, started=false, reroutes=0;

    function begin(stop,state) {
      const target=idx.stations.get(stop.station_id).node_id;
      const path=router.path(state.node,target);
      state.route=path ? [...path.edges] : null;
      return path;
    }
    function transfer(state,id,pickup,drop) {
      if(drop>state.load || pickup>stock.get(id)+drop || state.load-drop+pickup>state.capacity) return false;
      state.load+=pickup-drop;
      stock.set(id,stock.get(id)+drop-pickup);
      return true;
    }
    function recordStop(state,stop) {
      state.visits.push({...stop,edge_ids:state.leg});
      state.leg=[];
      state.route=null;
      state.index++;
    }
    function finish(state,error) {
      state.finished=now;
      if(error) {
        state.error=error;
        log.push({at:now,kind:"error",text:state.id+" · "+error});
      }
    }
    function progress(state) {
      while (state.index<state.stops.length) {
        const stop=state.stops[state.index], station=idx.stations.get(stop.station_id);
        if (!state.route && !begin(stop,state)) {
          finish(state,"No path to "+station.id);
          return;
        }
        if (state.route.length) {
          const edge=idx.edges.get(state.route.shift());
          const arrives=now+router.minutes(edge);
          if (arrives>input.deadline_minutes+EPS) {
            finish(state,"The route exceeds the deadline");
            return;
          }
          state.entered.push(edge.id);
          state.leg.push(edge.id);
          state.distance+=edge.distance_km;
          state.traversal={edge,start:now,arrives};
          return;
        }
        const {pickup=0,drop=0}=stop;
        const quantity=pickup+drop;
        if(serviceRate && quantity) {
          if(now+quantity*serviceRate>input.deadline_minutes+EPS){
            finish(state,"Service exceeds the deadline");
            return;
          }
          state.service={stop,pickup,drop,quantity,done:0,start:now,next:now+serviceRate};
          return;
        }
        if(!transfer(state,station.id,pickup,drop)) {
          finish(state,"Van capacity or stock limit exceeded");
          return;
        }
        if(quantity) state.lastOperation={kind:drop?"Unloading":"Loading",quantity,at:now};
        recordStop(state,stop);
      }
      finish(state);
    }
    function processService(state) {
      const task=state.service;
      const drop=task.drop>0 ? 1 : 0;
      const pickup=1-drop;
      if(!transfer(state,task.stop.station_id,pickup,drop)) {
        state.service=null;
        finish(state,"Van capacity or stock limit exceeded");
        return;
      }
      task.drop-=drop;
      task.pickup-=pickup;
      task.done++;
      if(task.done===task.quantity) {
        state.service=null;
        recordStop(state,task.stop);
        progress(state);
      } else task.next=task.start+(task.done+1)*serviceRate;
    }
    function apply(event) {
      router.block(event.edge_ids);
      log.push({at:now,kind:"closure",text:"Road closed · "+event.edge_ids.join(", ")});
      for (const state of states) {
        if (state.finished!==null || !state.route?.some(id=>router.closed.has(id))) continue;
        const node=state.traversal?.edge.to ?? state.node;
        const stop=state.stops[state.index];
        const newPath=router.path(node,idx.stations.get(stop.station_id).node_id);
        state.route=newPath ? [...newPath.edges] : null;
        reroutes++;
        log.push({at:now,kind:newPath?"reroute":"error",text:state.id+
          (newPath ? " · rerouted from "+node+" via "+newPath.edges.length+" road links" : " · no detour available yet")});
      }
    }
    const done=()=>started && states.every(s=>s.finished!==null);
    function advance(to) {
      if (!started) {started=true;for(const state of states) progress(state);}
      while (!done()) {
        const next=Math.min(events[nextEvent]?.at_minute ?? Infinity,
          ...states.map(s=>s.service?.next ?? s.traversal?.arrives ?? Infinity));
        if (next>to+EPS || next===Infinity) break;
        now=next;
        while (events[nextEvent] && events[nextEvent].at_minute<=now+EPS) apply(events[nextEvent++]);
        for (const state of states) {
          if(state.service && state.service.next<=now+EPS) {
            processService(state);
            continue;
          }
          if (!state.traversal || state.traversal.arrives>now+EPS) continue;
          state.node=state.traversal.edge.to;
          state.lastTraversal=state.traversal;
          state.traversal=null;
          progress(state);
        }
      }
      if (!done()) now=Math.max(now,to);
    }
    function activity(state) {
      const task=state.service;
      if(task) return {kind:task.drop?"Unloading":"Loading",quantity:task.quantity,done:task.done};
      const {start,end}=visualDelays(state), leg=state.traversal;
      if(start && now<leg.start+start) return state.lastOperation;
      if(end && now>=leg.arrives-end) return {kind:"Unloading",quantity:state.stops[state.index].drop};
      return null;
    }
    function visualDelays(state) {
      const operation=state.lastOperation, leg=state.traversal;
      if(serviceRate || !leg) return {start:0,end:0};
      const duration=leg.arrives-leg.start;
      const start=operation && state.leg.length===1 && Math.abs(leg.start-operation.at)<=EPS ?
        Math.min(.20,duration*.37) : 0;
      const end=state.route?.length===0 && state.stops?.[state.index]?.drop ?
        Math.min(.21,duration*.37) : 0;
      return {start,end};
    }
    function metrics() {
      const unmet=input.stations.reduce((sum,s)=>sum+Math.max(0,s.target-stock.get(s.id)),0);
      return {unmet,reroutes,distance:states.reduce((sum,s)=>sum+s.distance,0),
        finish:done()?Math.max(...states.map(s=>s.finished)):null,
        complete:done() && unmet===0 && states.every(s=>s.load===0 && !s.error && s.index===s.stops.length)};
    }
    function solution() {
      if (!metrics().complete) return null;
      return {routes:states.map(s=>({truck_id:s.id,stops:s.visits}))};
    }
    return {idx,router,plan,states,stock,events,log,advance,done,metrics,solution,activity,visualDelays,get now(){return now;}};
  }
  const api={validate,createRouter,makePlan,createSimulation,algorithms};
  if(typeof module!=="undefined" && module.exports) module.exports=api;
  else root.BenchmarkEngine=api;
})(globalThis);
