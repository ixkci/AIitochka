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

  function createRouter(input) {
    const closed=new Set();
    return {
      minutes:edge=>edge.travel_minutes[input.period],
      closed,
      block(ids){for(const id of ids) closed.add(id);},
    };
  }

  function createSimulation(input,plan) {
    const idx=validate(input);
    const router=createRouter(input);
    const states=plan.vans.map(v=>({
      id:v.id,node:v.start_node_id,capacity:v.capacity,load:0,stops:v.stops,index:0,
      leg:[],entered:[],visits:[],route:null,distance:0,finished:null,traversal:null,lastTraversal:null,error:null,
      lastOperation:null,
    }));
    const stock=new Map(input.stations.map(s=>[s.id,s.available]));
    const events=[...input.events].sort((a,b)=>a.at_minute-b.at_minute);
    const log=[];
    const replans=plan.replans.slice().sort((a,b)=>a.t-b.t);
    let now=0, nextEvent=0, nextReplan=0, started=false, reroutes=0;

    function begin(stop,state) {
      state.route=[...stop.edge_ids];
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
        if(!state.route) begin(stop,state);
        if (state.route.length) {
          const edge=idx.edges.get(state.route.shift());
          if(!edge || edge.from!==state.node || router.closed.has(edge.id)){
            finish(state,"Invalid or closed road in the planned path");
            return;
          }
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
        if(!transfer(state,station.id,pickup,drop)) {
          finish(state,"Van capacity or stock limit exceeded");
          return;
        }
        if(pickup || drop) state.lastOperation={kind:drop?"Unloading":"Loading",quantity:pickup+drop,at:now};
        recordStop(state,stop);
      }
      finish(state);
    }
    function apply(event) {
      router.block(event.edge_ids);
      log.push({at:now,kind:"closure",text:"Road closed · "+event.edge_ids.join(", ")});
    }
    const done=()=>started && states.every(s=>s.finished!==null);
    function advance(to) {
      if (!started) {started=true;for(const state of states) progress(state);}
      while (!done()) {
        const next=Math.min(events[nextEvent]?.at_minute ?? Infinity,replans[nextReplan]?.t ?? Infinity,
          ...states.map(s=>s.traversal?.arrives ?? Infinity));
        if (next>to+EPS || next===Infinity) break;
        now=next;
        while (events[nextEvent] && events[nextEvent].at_minute<=now+EPS) apply(events[nextEvent++]);
        while(replans[nextReplan]?.t<=now+EPS){
          const change=replans[nextReplan++];
          reroutes++;
          log.push({at:now,kind:"reroute",text:change.truck_id+" · rerouted from "+change.node_id+
            " via "+(change.new_path?.length ?? 0)+" road links"});
        }
        for (const state of states) {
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
      const {start,end}=visualDelays(state), leg=state.traversal;
      if(start && now<leg.start+start) return state.lastOperation;
      if(end && now>=leg.arrives-end) return {kind:"Unloading",quantity:state.stops[state.index].drop};
      return null;
    }
    function visualDelays(state) {
      const operation=state.lastOperation, leg=state.traversal;
      if(!leg) return {start:0,end:0};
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
  const api={validate,createSimulation};
  if(typeof module!=="undefined" && module.exports) module.exports=api;
  else root.BenchmarkEngine=api;
})(globalThis);
