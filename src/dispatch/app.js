(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const {cases:builtins,city:builtInCity}=globalThis.DispatchScenarios;
  const startHours={morning:7,daytime:10,evening:17,night:22};
  const events=$("events"), fleet=$("fleet"), theme=$("theme");
  const view=BenchmarkView.createView($("map"),$("tags"));
  const timeFormatter=new Intl.NumberFormat("en",{maximumFractionDigits:2});
  const display=n=>timeFormatter.format(n+1e-10);
  const safeId=input=>String(input.id||"scenario").replace(/[^a-zA-Z0-9._-]/g,"_");
  let input, sourceDocument, cityMap, schematic, sim, playing=false, timeOverride=null, shownLogs=-1;
  const lighting={blend:0,night:0,sunrise:0,sunset:0};

  function readCity(item) {
    const map=item.map;
    const point=p=>Array.isArray(p) && p.length>=2 && [p[0],p[1]].every(Number.isFinite);
    const line=(p,min)=>Array.isArray(p) && p.length>=min && p.every(point);
    const rows=(list,test)=>Array.isArray(list) && list.every(test);
    if(item.version!==1 || !map || !item.scenario ||
        !rows(item.scenario.nodes,n=>n && Number.isFinite(n.x_km) && Number.isFinite(n.y_km)) ||
        !rows(map.roads,r=>Array.isArray(r) && line(r[0],2) && [0,1,2].includes(r[1])) ||
        !rows(map.buildings,r=>Array.isArray(r) && line(r[0],3) && Number.isFinite(r[1]) && r[1]>0 &&
          (r[4]===undefined || rows(r[4],hole=>line(hole,3)))) ||
        !rows(map.terrain,r=>Array.isArray(r) && line(r[0],3) && ["green","urban","water"].includes(r[1])) ||
        !rows(item.scenario.stations,r=>r && (!r.point || point(r.point)))) {
      throw new Error("The Innopolis scenario must include a graph with coordinates, roads, buildings, and terrain.");
    }
    return map;
  }
  function upgradeCity(item) {
    if(item===builtInCity || item.scenario.id!==builtInCity.scenario.id ||
      !Array.isArray(item.map.origin) || !builtInCity.map.origin.every((value,i)=>value===item.map.origin[i])) return item;
    const labels=new Map(builtInCity.scenario.stations.map(s=>[s.id,s.label]));
    const stations=item.scenario.stations.map(s=>{
      const label=labels.get(s.id);
      return label && (!s.label || /\p{Script=Cyrillic}/u.test(s.label)) ? {...s,label} : s;
    });
    if(!stations.some(s=>s.id==="muse-of-tech")){
      const place=builtInCity.scenario.stations.find(s=>s.id==="muse-of-tech");
      const expected=builtInCity.scenario.nodes.find(n=>n.id===place.node_id);
      const target=item.scenario.nodes.find(n=>n.id===expected.id &&
        Math.hypot(n.x_km-expected.x_km,n.y_km-expected.y_km)<.00001);
      if(target){
        const total=stations.reduce((sum,s)=>sum+s.available,0);
        const quantity=Math.min(place.available,Math.max(0,200-total));
        stations.push({...place,available:quantity,target:quantity});
      }
    }
    const buildings=[...item.map.buildings];
    const hasPopov=b=>b[2]==="landmark-popov";
    const isMuseHotel=b=>b[2]==="hotel" && (
      /muse of tech|kravt/i.test(b[3]) ||
      b[0].every(([x,z])=>Math.hypot(x-119.3,z+334.8)<45)
    );
    for(const landmark of [hasPopov,isMuseHotel]){
      if(!buildings.some(landmark)) buildings.push(builtInCity.map.buildings.find(landmark));
    }
    return {...item,scenario:{...item.scenario,stations},map:{...item.map,buildings}};
  }
  const algorithmList=$("algorithm"), objectiveList=$("objective");
  const algorithmLabels={
    official_greedy:"Official greedy",nearest:"Nearest",hill_climber:"Hill climber",
    simulated_annealing:"Simulated annealing",genetic:"Genetic",
  };
  const registry=new Map();
  const pickRoad=$("pick-road");
  const mapElement=$("map"), pickStatus=$("pick-road-status");
  let pickingRoad=false, roadPress, hoveredRoad;
  const planningControls=[algorithmList,objectiveList,$("import"),pickRoad,
    ...["play","next","finish","reset","compare","export"].map($)];
  let roadGroups=[];
  let planning=false, activeAlgorithm, activeObjective;
  let compareCases=new Map(), calculationCase=null, calculationObjective;

  function selectCache(caseData) {
    if(calculationCase===caseData && calculationObjective===objectiveList.value) return;
    BenchmarkEngine.validate(caseData);
    compareCases=new Map();calculationCase=caseData;calculationObjective=objectiveList.value;
  }
  async function projected(caseData,algorithm) {
    if(compareCases.has(algorithm)) return compareCases.get(algorithm);
    const result=await DispatchPython.solve(caseData,algorithm,objectiveList.value);
    const preview=replayPlan(caseData,result);
    compareCases.set(algorithm,preview);
    return preview;
  }
  function replayPlan(caseData,result) {
    const routes=new Map(result.solution.routes.map(route=>[route.truck_id,route.stops]));
    const vans=[...caseData.trucks].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0)
      .map(truck=>({...truck,stops:routes.get(truck.id) || []}));
    const preview=BenchmarkEngine.createSimulation(caseData,{vans,replans:result.replans});
    preview.advance(caseData.deadline_minutes);
    const replay=preview.metrics(), official=result.metrics;
    if(replay.finish===null || Math.abs(replay.distance-official.distance_km)>.02 ||
      Math.abs(replay.finish-official.makespan_minutes)>.02 || replay.complete!==official.complete ||
      replay.unmet!==official.unmet_target){
      throw new Error("The browser could not replay the Python planner's route.");
    }
    return preview;
  }
  async function whilePlanning(task, {errorId="solver-error",resumePlayback=false}={}) {
    if(planning) return false;
    const wasPlaying=playing;
    planning=true;
    playing=false;
    for(const control of planningControls) control.disabled=true;
    if(resumePlayback) $("route-recalculating").hidden=false;
    else $("planner-progress").textContent="Calculating routes…";
    $(errorId).textContent="";
    try {
      await task();
      return true;
    } catch(error) {
      $(errorId).textContent=error.message;
      if(activeAlgorithm) algorithmList.value=activeAlgorithm;
      if(activeObjective) objectiveList.value=activeObjective;
      return false;
    } finally {
      planning=false;
      if(resumePlayback){
        $("route-recalculating").hidden=true;
        playing=wasPlaying && Boolean(sim) && !sim.done();
      }
      $("planner-progress").textContent="";
      for(const control of planningControls) control.disabled=!registry.size;
      if(sim) drawUI();
      else for(const id of ["play","next","finish","reset","compare","export"]) $(id).disabled=true;
    }
  }
  function reportRow(...values) {
    const row=document.createElement("tr");
    for(const value of values){
      const cell=document.createElement("td");
      if(value instanceof HTMLElement) cell.append(value);
      else cell.textContent=value;
      row.append(cell);
    }
    return row;
  }
  function renderPlan(preview) {
    const stationName=id=>{
      const station=preview.idx.stations.get(id);
      return station?.label || station?.name || id;
    };
    $("allocation-rows").replaceChildren(...input.stations.map(s=>
      reportRow(stationName(s.id),s.available,s.target,preview.stock.get(s.id))));
    const rows=[];
    for(const [i,state] of preview.states.entries()){
      const truck=preview.plan.vans[i];
      let node=truck.start_node_id;
      let previous=stationName(input.stations.find(s=>s.node_id===node)?.id || node);
      for(const [index,stop] of truck.stops.entries()){
        const arrival=preview.idx.stations.get(stop.station_id).node_id;
        const name=stationName(stop.station_id);
        const actual=state.visits[index];
        const ids=actual?.edge_ids ?? stop.edge_ids;
        const path=document.createElement("details"), title=document.createElement("summary");
        const change=stop.pickup?"+"+stop.pickup:"−"+stop.drop;
        title.textContent=previous+" → "+name+" ("+change+")";
        path.append(title);
        if(ids){
          const edges=ids.map(id=>preview.idx.edges.get(id));
          path.append([node,...edges.map(edge=>edge.to)].join(" → "));
          if(!actual) path.append(" · planned");
          rows.push(reportRow(truck.id+" / "+(index+1),path,
            display(edges.reduce((sum,edge)=>sum+preview.router.minutes(edge),0))));
        } else {
          path.append("No path available");
          rows.push(reportRow(truck.id+" / "+(index+1),path,"—"));
        }
        node=arrival;previous=name;
      }
    }
    $("route-rows").replaceChildren(...(rows.length?rows:[reportRow("—","No stops","—")]));
  }
  function renderComparison() {
    const rows=[...registry].map(([id,label])=>{
      const metrics=compareCases.get(id)?.metrics();
      const row=reportRow(label,metrics?display(metrics.distance):"—",
        metrics?.finish!=null?display(metrics.finish):"—",metrics?.unmet ?? "—",
        metrics?(metrics.complete?"Complete":"Incomplete"):"—");
      if(id===algorithmList.value) row.setAttribute("aria-current","true");
      return row;
    });
    $("compare-rows").replaceChildren(...rows);
  }
  async function load(item, keepCamera=false, prepared=null) {
    const raw=item;
    if(item?.format==="innopolis-map" && item!==sourceDocument){
      readCity(item);
      item=upgradeCity(item);
    }
    const map=raw===sourceDocument?cityMap:item?.format==="innopolis-map"?item.map:null;
    const caseData=raw===sourceDocument?input:map?item.scenario:item;
    selectCache(caseData);
    const preview=prepared || await projected(caseData,algorithmList.value);
    if(prepared) compareCases.set(algorithmList.value,prepared);
    activeAlgorithm=algorithmList.value;activeObjective=objectiveList.value;
    const initialized=BenchmarkEngine.createSimulation(caseData,preview.plan);
    playing=false;
    timeOverride=null;
    sim=initialized;input=caseData;sourceDocument=raw;cityMap=map;
    schematic=caseData.difficulty==="city" && caseData.synthetic===true;
    shownLogs=-1;
    $("case-id").textContent=(typeof item.title==="string" && map ? item.title : input.id)||"Custom scenario";
    $("subtitle").textContent=map?"Innopolis · Road network from OpenStreetMap":
      schematic?"Innopolis · Schematic road network":"Benchmarks v2 · Road network and van routes";
    configureRoads();
    $("city-credit").hidden=!map;
    $("map").dataset.mode=map?"city":schematic?"innopolis-schematic":"benchmark";
    view.setup(input,sim,map,keepCamera);
    const tracking=$("follow-van"), tracked=keepCamera?tracking.value:"";
    tracking.replaceChildren(new Option("Full map",""),...sim.states.map(state=>new Option("Follow "+state.id,state.id)));
    if(sim.states.some(state=>state.id===tracked)) tracking.value=tracked;
    $("file-error").textContent="";
    $("solver-error").textContent="";
    renderPlan(preview);
    renderComparison();
  }
  function configureRoads() {
    setRoadPicking(false);
    const groups=new Map();
    const nodeName=id=>sim.idx.nodes.get(id).name || id;
    for(const edge of input.edges){
      const [from,to]=[edge.from,edge.to].sort();
      const key=JSON.stringify([from,to]);
      if(!groups.has(key)) groups.set(key,{from,to,label:nodeName(from)+" ↔ "+nodeName(to),street:"",ids:[]});
      const road=groups.get(key);
      road.street ||= edge.street_name || "";
      road.ids.push(edge.id);
    }
    roadGroups=[...groups.values()].map(road=>({...road,label:road.street?road.street+" · "+road.label:road.label}));
  }
  function lightMinute() {return timeOverride ?? (startHours[input.period]*60+sim.now)%1440;}
  function clockLabel(minute) {
    return String(Math.floor(minute/60)).padStart(2,"0")+":"+String(Math.floor(minute%60)).padStart(2,"0");
  }
  const sunriseMinute=405, sunsetMinute=1205;
  function smoothRange(from,to,minute) {
    const t=Math.max(0,Math.min(1,(minute-from)/(to-from)));
    return t*t*(3-2*t);
  }
  function timeLighting(minute) {
    const sunrise=smoothRange(330,sunriseMinute,minute)*(1-smoothRange(sunriseMinute,480,minute));
    const sunset=smoothRange(1110,sunsetMinute,minute)*(1-smoothRange(sunsetMinute,1305,minute));
    const night=1-smoothRange(330,480,minute)+smoothRange(1110,1305,minute);
    return {blend:night,night,sunrise,sunset};
  }
  function mapLighting() {
    const mode=theme.value;
    if(mode==="sunrise" || mode==="sunset") return timeLighting(mode==="sunrise"?sunriseMinute:sunsetMinute);
    const target=timeLighting(lightMinute());
    if(mode==="auto") return target;
    return {blend:mode==="dark"?1:0,night:target.night,sunrise:0,sunset:0};
  }
  function row(element,left,right,color) {
    const li=document.createElement("li"), key=document.createElement("strong"), val=document.createElement("span");
    if(color){
      const dot=document.createElement("i");
      dot.style.setProperty("--van",color);
      key.append(dot);
    }
    key.append(document.createTextNode(left));val.className="load";val.textContent=right;
    li.append(key,val);element.append(li);
  }
  function renderLogs() {
    if(shownLogs===sim.log.length) return;
    shownLogs=sim.log.length;
    events.replaceChildren();
    if(!shownLogs){
      row(events,"Road closures applied","0");
      return;
    }
    for (const data of sim.log) {
      const li=document.createElement("li"), time=document.createElement("time");
      li.dataset.kind=data.kind;
      time.textContent=display(data.at)+" min";
      li.append(time,document.createTextNode(data.text));
      events.append(li);
    }
    events.scrollTop=events.scrollHeight;
  }
  function drawUI() {
    const result=sim.metrics();
    const totalRemaining=sim.states.reduce((sum,state)=>{
      const e=state.traversal;
      return sum+(e ? e.edge.distance_km*Math.max(0,(e.arrives-sim.now)/(e.arrives-e.start)) : 0);
    },0);
    $("km").textContent=display(Math.max(0,result.distance-totalRemaining));
    $("makespan").textContent=result.finish===null?"—":display(result.finish);
    $("deficit").textContent=result.unmet;
    $("reroutes").textContent=result.reroutes;
    const finished=sim.done();
    $("status").textContent=finished ?
      (result.complete ? "Solution complete · complete: true" : "Solution incomplete · complete: false") :
      (playing?"Simulation running":sim.now>0?"Simulation paused":"Plan ready") + " · deadline "+input.deadline_minutes+" min";
    $("status").dataset.error=String(finished && !result.complete);
    $("play").textContent=playing?"Pause":finished?"Restart":sim.now>0?"Resume":"Start";
    const next=sim.events.find(e=>e.at_minute>sim.now+1e-9);
    $("next").disabled=finished || !next;
    $("finish").disabled=finished;
    pickRoad.disabled=finished || sim.now+.001>=input.deadline_minutes ||
      !roadGroups.some(road=>road.ids.some(id=>!sim.router.closed.has(id)));
    if(pickRoad.disabled && pickingRoad) setRoadPicking(false);
    $("export").disabled=!result.complete;
    $("export-hint").textContent=result.complete ? "The export includes edge_ids and uses [] for a stop at the current node."
      : "Available after a complete run.";
    fleet.replaceChildren();
    for(const [i,s] of sim.states.entries()){
      const handling=sim.activity(s);
      const task=handling ? handling.kind+(handling.done===undefined ? "" : " "+handling.done+"/"+handling.quantity) : "";
      const state=s.error?"Error":s.finished!==null?"Finished at "+display(s.finished)+" min":
        task || (s.traversal?(cityMap ? (s.traversal.edge.street_name || "In transit") :
          s.traversal.edge.from+" → "+s.traversal.edge.to):cityMap?"At start":s.node);
      row(fleet,s.id+" · "+state,s.load+" / "+s.capacity,BenchmarkView.vanColor(i));
    }
    renderLogs();
  }
  function advance(minute) {
    sim.advance(minute);
    if(sim.done()) playing=false;
    drawUI();
  }
  function drawFrame() {
    const time=lightMinute(), label=clockLabel(time);
    $("clock").textContent=label+" · "+display(sim.now)+" min elapsed";
    $("light-time").value=label;
    $("light-slider").setAttribute("aria-valuetext",label);
    if(timeOverride===null && document.activeElement!==$("light-slider")) $("light-slider").value=Math.floor(time);
    view.draw(sim,lighting);
  }
  function exported() {
    const solution=sim.solution();
    if(!solution) return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(solution,null,2)+"\n"],{type:"application/json"}));
    const a=document.createElement("a");
    a.href=url;
    a.download=safeId(input)+".solution.json";
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1200);
  }
  $("import").onchange=async e=>{
    const file=e.target.files[0];
    if(!file) return;
    await whilePlanning(async()=>{
      const data=JSON.parse((await file.text()).replace(/^\uFEFF/,""));
      await load(data);
    },{errorId:"file-error"});
    e.target.value="";
  };
  $("play").onclick=async()=>{
    if(sim.done() && !await whilePlanning(()=>load(sourceDocument,true))) return;
    playing=!playing;
    if(playing) advance(sim.now);
    else drawUI();
  };
  $("next").onclick=()=>{
    const next=sim.events.find(e=>e.at_minute>sim.now+1e-9);
    if(next){playing=false;advance(next.at_minute);}
  };
  $("finish").onclick=()=>{
    playing=false;advance(input.deadline_minutes);
  };
  $("reset").onclick=()=>whilePlanning(()=>load(sourceDocument,true));
  const changeSolver=()=>whilePlanning(()=>load(sourceDocument || builtins[0],true));
  algorithmList.onchange=changeSolver;
  objectiveList.onchange=changeSolver;
  $("compare").onclick=()=>whilePlanning(async()=>{
    selectCache(input);
    const failures=[];
    for(const [algorithm,label] of registry){
      try {await projected(input,algorithm);}
      catch(error) {failures.push(label+": "+error.message);}
    }
    renderComparison();
    if(failures.length) throw new Error(failures.join(" · "));
  });
  function setRoadPicking(active) {
    pickingRoad=active;
    roadPress=hoveredRoad=null;
    pickRoad.setAttribute("aria-pressed",String(active));
    mapElement.toggleAttribute("data-picking-road",active);
    pickStatus.hidden=!active;
    pickStatus.textContent=active?"Click a road on the map. Press Esc to cancel.":"";
    view.highlightRoad(null);
  }
  pickRoad.onclick=()=>setRoadPicking(!pickingRoad);
  const onCanvas=e=>e.target instanceof HTMLCanvasElement;
  mapElement.addEventListener("pointermove",e=>{
    if(!pickingRoad || !onCanvas(e)) return;
    const road=view.pickRoad(e.clientX,e.clientY,roadGroups);
    hoveredRoad=road && {road,x:e.clientX,y:e.clientY};
    view.highlightRoad(road);
    pickStatus.textContent=road?.label || "Click a road on the map. Press Esc to cancel.";
  });
  function clearRoadHighlight(){
    hoveredRoad=null;
    view.highlightRoad(null);
  }
  mapElement.addEventListener("pointerleave",clearRoadHighlight);
  mapElement.addEventListener("wheel",clearRoadHighlight,{passive:true});
  mapElement.addEventListener("pointerdown",e=>{
    if(!pickingRoad || !onCanvas(e) || e.button!==0) return;
    const x=e.clientX,y=e.clientY;
    const road=hoveredRoad && Math.hypot(x-hoveredRoad.x,y-hoveredRoad.y)<=5
      ? hoveredRoad.road : view.pickRoad(x,y,roadGroups);
    roadPress={x,y,road};
  });
  mapElement.addEventListener("click",e=>{
    if(!pickingRoad || !roadPress || !onCanvas(e)) return;
    const {x,y,road}=roadPress;
    roadPress=null;
    if(road && Math.hypot(e.clientX-x,e.clientY-y)<=5) closeSelectedRoad(road);
  });
  window.addEventListener("keydown",e=>{
    if(e.key==="Escape" && pickingRoad) setRoadPicking(false);
  });
  function closeSelectedRoad(road){
    setRoadPicking(false);
    return whilePlanning(async()=>{
      if(!road || sim.done()) return;
      const edgeIds=road.ids.filter(id=>!sim.router.closed.has(id));
      if(!edgeIds.length) return;
      const minute=sim.now, at=minute+.001;
      if(at>=input.deadline_minutes) return;
      const updated={...input,events:[...input.events,{at_minute:at,edge_ids:edgeIds}]};
      const solution={routes:sim.plan.vans.map(van=>({truck_id:van.id,stops:van.stops}))};
      const result=await DispatchPython.replay(updated,solution,activeObjective);
      const preview=replayPlan(updated,result);
      const prefix=BenchmarkEngine.createSimulation(updated,preview.plan);
      if(minute>0 || sim.states.some(state=>state.entered.length)) prefix.advance(minute);
      if(prefix.states.some((state,i)=>state.entered.join()!==sim.states[i].entered.join() ||
        state.index!==sim.states[i].index)){
        throw new Error("This closure would change a part of the route that has already been driven.");
      }
      const documentWithClosure=cityMap ? {...sourceDocument,map:cityMap,scenario:updated} : updated;
      const mapTime=timeOverride;
      await load(documentWithClosure,true,preview);
      timeOverride=mapTime;
      sim.advance(at);
    },{resumePlayback:true});
  }
  $("export").onclick=exported;
  $("plus").onclick=()=>view.zoom(1.21);
  $("minus").onclick=()=>view.zoom(1/1.21);
  $("fit").onclick=()=>{$("follow-van").value="";view.fit();};
  $("follow-van").onchange=e=>view.follow(e.target.value);
  $("light-slider").oninput=e=>{timeOverride=Number(e.target.value);};
  $("speed").oninput=e=>{
    const label="×"+display(Number(e.target.value));
    $("speed-label").value=label;
    e.target.setAttribute("aria-valuetext",label);
  };
  $("sync").onclick=()=>{timeOverride=null;};
  const reduced=window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let last=performance.now();
  function frame(now) {
    const dt=Math.max(0,Math.min(.10,(now-last)/1000));
    last=now;
    if(!sim){requestAnimationFrame(frame);return;}
    if(playing) advance(sim.now+dt*Number($("speed").value)*(cityMap ? .10 : .40));
    const target=mapLighting(), mix=1-Math.exp(-dt*5);
    for(const key of Object.keys(lighting)){
      const delta=target[key]-lighting[key];
      lighting[key]=reduced || Math.abs(delta)<.003 ? target[key] : lighting[key]+delta*mix;
    }
    drawFrame();
    requestAnimationFrame(frame);
  }
  whilePlanning(async()=>{
    for(const id of await DispatchPython.algorithms()){
      const label=algorithmLabels[id] || id.replaceAll("_"," ");
      registry.set(id,label);
      algorithmList.add(new Option(label,id));
    }
    await load(builtins[0]);
    Object.assign(lighting,mapLighting());
  });
  requestAnimationFrame(frame);
  DispatchAssets.load().then(assets=>{
    view.setAssets(assets);
    if(sim) view.setup(input,sim,cityMap,true);
    $("map").dataset.assetStatus="ready";
  }).catch(error=>{
    $("map").dataset.assetStatus="failed";
    $("file-error").textContent="Could not load the GLB models."+error.message;
  });
})();
