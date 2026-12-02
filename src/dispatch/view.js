(function (root) {
  "use strict";
  const vanColors=[0x60e2c5,0xffc475,0x9bb7ff,0xe89ff1,0xf5eb82];
  const vanColor=index=>"#"+vanColors[index].toString(16).padStart(6,"0");

  function layout(nodes,edges) {
    let pairs;
    if (nodes.every(n=>Number.isFinite(n.x_km) && Number.isFinite(n.y_km))) {
      pairs=nodes.map(n=>[n.x_km,-n.y_km]);
    } else {
      const count=nodes.length, ix=new Map(nodes.map((n,i)=>[n.id,i]));
      const grouped=new Set();
      const links=edges.flatMap(e=>{
        const a=ix.get(e.from), b=ix.get(e.to), key=[a,b].sort().join(":");
        if (grouped.has(key)) return [];
        grouped.add(key);
        return [[a,b]];
      });
      pairs=nodes.map((_,i)=>[Math.cos(i*2.39996)*Math.sqrt(i+1)*9,Math.sin(i*2.39996)*Math.sqrt(i+1)*9]);
      for (let iteration=0;iteration<160;iteration++) {
        const force=pairs.map(([x,z])=>[-x*.006,-z*.006]);
        const push=(i,j,dx,dz)=>{force[i][0]+=dx;force[i][1]+=dz;force[j][0]-=dx;force[j][1]-=dz;};
        for(let i=0;i<count;i++) for(let j=i+1;j<count;j++){
          const dx=pairs[j][0]-pairs[i][0], dz=pairs[j][1]-pairs[i][1], d=Math.max(2,Math.hypot(dx,dz));
          push(i,j,-dx*110/(d*d*d),-dz*110/(d*d*d));
        }
        for(const [i,j] of links){
          const dx=pairs[j][0]-pairs[i][0], dz=pairs[j][1]-pairs[i][1], d=Math.max(2,Math.hypot(dx,dz));
          push(i,j,dx*(d-25)*.017,dz*(d-25)*.017);
        }
        for(const [i,p] of pairs.entries()){p[0]+=force[i][0]*.45;p[1]+=force[i][1]*.45;}
      }
    }
    const xs=pairs.map(p=>p[0]), zs=pairs.map(p=>p[1]);
    const x=(Math.min(...xs)+Math.max(...xs))/2, z=(Math.min(...zs)+Math.max(...zs))/2;
    const scale=76/Math.max(1,Math.max(...xs)-Math.min(...xs),Math.max(...zs)-Math.min(...zs));
    return new Map(nodes.map((n,i)=>[n.id,{x:(pairs[i][0]-x)*scale,z:(pairs[i][1]-z)*scale}]));
  }

  function createView(map,tags) {
    let renderer;
    try { renderer=new THREE.WebGLRenderer({antialias:true,alpha:false}); }
    catch(error) {
      document.getElementById("map-warning").dataset.show="true";
        return {setup(){},setAssets(){},draw(){},zoom(){},fit(){},follow(){},pickRoad(){},highlightRoad(){}};
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,2));
    map.prepend(renderer.domElement);
    const scene=new THREE.Scene();
    scene.background=new THREE.Color();
    scene.fog=new THREE.Fog(0x101c2a,147,330);
    const ambient=new THREE.HemisphereLight(0xcbe4ff,0x475465,2.4);
    const sun=new THREE.DirectionalLight(0xffeddb,2.2);
    sun.position.set(-45,70,44);
    scene.add(ambient,sun);
    const camera=new THREE.PerspectiveCamera(36,1,.6,525);
    const target=new THREE.Vector3();
    const canvas=renderer.domElement;
    let dirty=true;
    const nav=DispatchNavigation.attach(canvas,map,target,document.getElementById("north"),()=>{dirty=true;});
    let current, city=null, positions, graph, assets=null, scooterPool=null, popovCenter=null, lastDraw=performance.now();
    let following=null, currentRouter;
    let routesGroup, blockGroup, roadHighlight, markers=[], junctions=[], vans=[], lastRoads="", lastLight, parkingKey="";
    const assetGeometries=new Set();
    const themed=[];
    const resource=(light,dark,unlit=true)=>{
      const m=unlit ? new THREE.MeshBasicMaterial() : new THREE.MeshLambertMaterial();
      themed.push([m,new THREE.Color(light),new THREE.Color(dark)]);
      return m;
    };
    const podium=resource(0xccdadf,0x202c3b,false), top=resource(0xeff4f1,0x263645);
    const gridMat=new THREE.LineBasicMaterial({transparent:true,opacity:.31});
    themed.push([gridMat,new THREE.Color(0x829eaa),new THREE.Color(0x71899c)]);
    const roadOutline=resource(0xa6b8bf,0x41586c), road=resource(0xcbd6d6,0x4c6275);
    const centerMark=resource(0xf4f3e5,0x849ab0);
    const benchmarkRoadWidth=1.56;
    let benchmarkArms=new Map();
    const cityGrass=resource(0xbcd1b3,0x26433d);
    const cityLand=resource(0xdce9da,0x1c302c);
    const cityUrban=resource(0xe4e9dc,0x2d3e40);
    const cityWater=resource(0x9ebed2,0x213a50);
    const cityMinor=resource(0xeeeef1,0x4d6370);
    const cityMain=resource(0xf6e5bb,0x536e87);
    const cityFoot=resource(0xd2dccd,0x3d554b);
    const facade=resource(0xd5c4b1,0x50687c,false);
    const roof=resource(0xc5b6a8,0x455b70,false);
    const popovGlass=resource(0x567d9d,0x425e86,false);
    const popovBands=resource(0xd2d8d8,0x617587);
    const popovRoof=resource(0x586776,0x344962,false);
    const campusGlass=resource(0x385968,0x304b60,false);
    const campusTrim=resource(0xe4e0d5,0x93a4b2,false);
    const campusMetal=resource(0x56606a,0x394857,false);
    const universityRoof=resource(0x363431,0x394857,false);
    const universityFins=resource(0xbb8b59,0x9b7047,false);
    const dormitoryPanels=[
      resource(0xb8753a,0x936138,false),
      resource(0xd09453,0xa37044,false),
      resource(0x9b5b32,0x774d39,false),
    ];
    const closedMat=new THREE.MeshBasicMaterial({color:0xff756a});
    const selectedRoadMat=new THREE.MeshBasicMaterial({color:0xffcf65});
    const cityWindows=new THREE.MeshBasicMaterial({color:0x9db6c6});
    const amber=new THREE.Color(0xffba70), windowDay=new THREE.Color(0x86a1b5);
    const mintA=new THREE.Color(0xe4eeed), mintB=new THREE.Color(0x152334);
    const morningSky=new THREE.Color(0xf5cba7), eveningSky=new THREE.Color(0xc58291);
    const morningTint=new THREE.Color(0xffe6c6), eveningTint=new THREE.Color(0xf4bfd0);
    const daylightSun=new THREE.Color(0xffeddb), morningSun=new THREE.Color(0xffbc77);
    const eveningSun=new THREE.Color(0xff956b), materialTint=new THREE.Color();
    const laneMat=vanColors.map(c=>new THREE.MeshBasicMaterial({color:c,side:THREE.DoubleSide}));
    const routeGeometry=new THREE.BoxGeometry(1,1,1);
    const meshBox=(parent,w,h,d,x,y,z,material)=>{
      const m=new THREE.Mesh(routeGeometry,material);
      m.scale.set(w,h,d);m.position.set(x,y,z);parent.add(m);return m;
    };
    function segment(parent,a,b,width,height,material,offset=0) {
      const dx=b.x-a.x,dz=b.z-a.z,len=Math.hypot(dx,dz);
      if (len<1e-5) return;
      const m=meshBox(parent,width,.045,len+width*.11,(a.x+b.x)/2-dz*offset/len,height,
        (a.z+b.z)/2+dx*offset/len,material);
      m.rotation.y=Math.atan2(dx,dz);
    }
    function buildPlatform() {
      meshBox(graph,102,2.6,102,0,-1.47,0,podium);
      meshBox(graph,101.7,.1,101.7,0,-.12,0,top);
      const vertices=[];
      for(let x=-45;x<=45;x+=5) vertices.push(x,-.045,-49,x,-.045,49,-49,-.045,x,49,-.045,x);
      const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
      graph.add(new THREE.LineSegments(geometry,gridMat));
    }
    const pointCity=([x,z])=>({x:(x-100)*.042,z:(z-20)*.042});
    function cityPath(raw,shape) {
      raw.forEach((p,i)=>{
        const {x,z}=pointCity(p);
        if(i) shape.lineTo(x,-z);else shape.moveTo(x,-z);
      });
      shape.closePath();
      return shape;
    }
    const cityShape=raw=>cityPath(raw,new THREE.Shape());
    // OpenStreetMap contour vertices identify the three buildings on older Innopolis JSON maps too.
    const lobachevskyCorners=[[416.2,-47.7],[631.3,-174.8],[496.7,-156.5]];
    function buildingVolume(shape,depth,ground,cap,wall) {
      const body=new THREE.Mesh(new THREE.ExtrudeGeometry(shape,{
        depth:depth*.042,bevelEnabled:false,steps:1,
      }),[cap,wall]);
      body.rotation.x=-Math.PI/2;
      body.position.y=ground*.042;
      graph.add(body);
    }
    function campusFacade(outline,height,details,academic) {
      const area=outline.reduce((sum,[x,z],i)=>{
        const [u,v]=outline[(i+1)%outline.length];
        return sum+x*v-z*u;
      },0);
      for(const [i,p] of outline.entries()){
        const a=pointCity(p), b=pointCity(outline[(i+1)%outline.length]);
        const dx=b.x-a.x,dz=b.z-a.z,span=Math.hypot(dx,dz);
        if(span<.001) continue;
        const yaw=-Math.atan2(dz,dx), outward=Math.sign(area)/span;
        const edge=(material,t,y,w,h,depth,offset=0)=>{
          details.get(material).push([
            a.x+dx*t+dz*outward*offset,y,a.z+dz*t-dx*outward*offset,yaw,w,h,depth,
          ]);
        };
        edge(campusTrim,.5,height-.031,span,.058,.06);
        if(!academic){
          const floors=Math.max(2,Math.round(height/.132));
          const panels=Math.max(1,Math.floor(span/.158));
          for(let col=0;col<panels;col++){
            const material=(col+i)%6<3 ? dormitoryPanels[(i+col)%3] : campusMetal;
            edge(material,(col+.5)/panels,height*.49+.022,span/panels*.42,height*.89,.027,.009);
          }
          for(let floor=1;floor<floors;floor++) edge(campusTrim,.5,height*floor/floors,span,.013,.028,.008);
          continue;
        }
        const fins=Math.floor(span/.051);
        for(let col=0;col<fins;col++){
          const t=(col+.5)/fins;
          const wave=.5+.5*Math.cos(t*10+i*.83);
          const foot=.15+wave*.040, head=height-.052, depth=.014+wave*.018;
          const material=span<1.12 ? campusTrim : universityFins;
          edge(material,t,(head+foot)/2,.016,head-foot,depth,depth*.28);
        }
        edge(campusMetal,.5,.106,span,.034,.032,.009);
      }
    }
    function ribbon(raw,width,y,verts,capEnds=false) {
      const points=[];
      for(const p of raw) if(!points.length || length(points.at(-1),p)>.0005) points.push(p);
      if(points.length<2) return;
      const half=width/2, closed=points.length>3 && length(points[0],points.at(-1))<.001;
      if(closed) points.pop();
      const wrapped=closed ? points.concat(points[0]) : points;
      const normals=wrapped.slice(1).map((b,i)=>{
        const a=wrapped[i],d=length(a,b);
        return {x:(b.z-a.z)/d,z:(a.x-b.x)/d};
      });
      const offset=points.map((_,i)=>{
        const before=normals[i-1] || (closed?normals.at(-1):normals[0]);
        const after=normals[i] || normals.at(-1);
        const x=before.x+after.x,z=before.z+after.z,l=Math.hypot(x,z);
        if(l<.10) return {x:after.x*half,z:after.z*half};
        const factor=half/Math.max(.45,(x*after.x+z*after.z)/l);
        return {x:x/l*factor,z:z/l*factor};
      });
      const at=(p,n,s)=>[p.x+n.x*s,y,p.z+n.z*s];
      for(let i=0;i<normals.length;i++){
        const j=(i+1)%points.length,a=points[i],b=points[j],u=offset[i],v=offset[j];
        verts.push(...at(a,u,1),...at(a,u,-1),...at(b,v,1),...at(a,u,-1),...at(b,v,-1),...at(b,v,1));
      }
      if(capEnds && !closed) for(const cap of [points[0],points.at(-1)]){
        for(let i=0;i<12;i++){
          const a=i*-Math.PI/6,b=(i+1)*-Math.PI/6;
          verts.push(cap.x,y,cap.z,cap.x+Math.cos(a)*half,y,cap.z+Math.sin(a)*half,
            cap.x+Math.cos(b)*half,y,cap.z+Math.sin(b)*half);
        }
      }
    }
    function roadMesh(vertices,material) {
      const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
      graph.add(new THREE.Mesh(geometry,material));
    }
    function cityLine(lines,width,y,mat) {
      const vertices=[];
      for(const path of lines) ribbon(path.map(pointCity),width,y,vertices,true);
      roadMesh(vertices,mat);
    }
    const roadKey=(from,to)=>JSON.stringify([from,to].sort());
    const sampleBend=bend=>Array.from({length:13},(_,i)=>onCorner(bend,i/12));
    function roadDisc(point,radius,y,vertices) {
      for(let i=0;i<24;i++){
        const a=-i*Math.PI/12, b=-(i+1)*Math.PI/12;
        vertices.push(point.x,y,point.z,point.x+Math.cos(a)*radius,y,point.z+Math.sin(a)*radius,
          point.x+Math.cos(b)*radius,y,point.z+Math.sin(b)*radius);
      }
    }
    function buildBenchmarkRoads(input,parkingNodes) {
      const neighbors=new Map(input.nodes.map(({id})=>[id,new Set()]));
      for(const {from,to} of input.edges){
        if(from===to || length(positions.get(from),positions.get(to))<.001) continue;
        neighbors.get(from).add(to);
        neighbors.get(to).add(from);
      }
      const ports=new Map(), intersections=[], curves=[], arms=[];
      for(const [id,links] of neighbors){
        const center=positions.get(id), adjacent=[...links];
        if(adjacent.length===2 && !parkingNodes.has(id)){
          const bend=corner(positions.get(adjacent[0]),center,positions.get(adjacent[1]));
          if(bend){
            ports.set(id,new Map([[adjacent[0],bend.entry],[adjacent[1],bend.exit]]));
            curves.push(sampleBend(bend));
            continue;
          }
        }
        if(!adjacent.length) continue;
        const radius=adjacent.length===1 ? .78 : 1.18;
        intersections.push({point:center,radius});
        for(let i=0;i<adjacent.length;i++) for(let j=i+1;j<adjacent.length;j++){
          const bend=corner(positions.get(adjacent[i]),center,positions.get(adjacent[j]));
          if(bend) curves.push(sampleBend(bend));
        }
      }
      benchmarkArms=new Map();
      for(const [from,links] of neighbors) for(const to of links){
        const key=roadKey(from,to);
        if(benchmarkArms.has(key)) continue;
        const a=ports.get(from)?.get(to) || positions.get(from);
        const b=ports.get(to)?.get(from) || positions.get(to);
        benchmarkArms.set(key,{a,b});
        arms.push({a,b,insetA:ports.has(from)?0:1.55,insetB:ports.has(to)?0:1.55});
      }
      const paths=[...arms.map(({a,b})=>[a,b]),...curves], parkingRoads=[];
      for(const [width,y,material] of [[benchmarkRoadWidth,.055,roadOutline],[1.22,.116,road]]){
        const vertices=[];
        for(const path of paths) ribbon(path,width,y,vertices,true);
        for(const {point,radius} of intersections) roadDisc(point,radius-(benchmarkRoadWidth-width)/2,y,vertices);
        roadMesh(vertices,material);
      }
      for(const path of paths) for(let i=1;i<path.length;i++){
        parkingRoads.push({a:path[i-1],b:path[i],half:benchmarkRoadWidth/2});
      }
      for(const {point,radius} of intersections) parkingRoads.push({a:point,b:point,half:radius});
      const paint=[];
      for(const {a,b,insetA,insetB} of arms){
        const lengthAB=length(a,b);
        for(let start=insetA+.12;start+.42<lengthAB-insetB;start+=1.24){
          const end=Math.min(start+.66,lengthAB-insetB);
          ribbon([lerpPoint(a,b,start/lengthAB),lerpPoint(a,b,end/lengthAB)],.065,.128,paint);
        }
      }
      roadMesh(paint,centerMark);
      return parkingRoads;
    }
    function buildCity() {
      meshBox(graph,302,.4,302,0,-.32,0,cityLand);
      const fills={green:cityGrass,urban:cityUrban,water:cityWater};
      for(const [outline,kind] of city.terrain){
        if(outline.length<3 || !fills[kind]) continue;
        const land=new THREE.Mesh(new THREE.ShapeGeometry(cityShape(outline)),fills[kind]);
        land.rotation.x=-Math.PI/2;
        land.position.y={urban:-.09,green:-.06,water:-.03}[kind];
        graph.add(land);
      }
      for(const [kind,width,y,mat] of [[0,.09,.015,cityFoot],[1,.29,.037,cityMinor],[2,.48,.061,cityMain]]) {
        const lines=city.roads.filter(r=>r[1]===kind).map(r=>r[0]);
        if(kind) cityLine(lines,width+.055,y-.010,roadOutline);
        cityLine(lines,width,y,mat);
      }
      const lights=[];
      const university=city.buildings.find(b=>b[2]==="university");
      const universityCorners=new Set(university?.[0].map(p=>p.join(",")));
      const facadeDetails=new Map([campusTrim,campusMetal,universityFins,...dormitoryPanels].map(mat=>[mat,[]]));
      for(const [outline,height,kind,,holes] of city.buildings) {
        if(outline.length<3 || height<=0) continue;
        if(kind==="yes" && university && height<university[1] &&
          outline.every(p=>universityCorners.has(p.join(",")))) continue;
        const shape=cityShape(outline);
        for(const hole of holes || []) shape.holes.push(cityPath(hole,new THREE.Path()));
        const lobachevsky=kind==="commercial" && lobachevskyCorners.some(([x,z])=>
          outline.some(([u,v])=>Math.hypot(x-u,z-v)<.6));
        const [x,z]=outline[0];
        const campus=university && university[0].some(([u,v])=>Math.hypot(x-u,z-v)<270);
        if(kind==="landmark-popov" || lobachevsky) {
          const floors=kind==="landmark-popov" ? 7 : 5, step=height/floors;
          for(let floor=0;floor<floors;floor++){
            buildingVolume(shape,step*.78,floor*step,popovRoof,popovGlass);
            buildingVolume(shape,step*.22,(floor+.78)*step,popovRoof,popovBands);
          }
        } else if(kind==="university" || (campus && kind==="dormitory")){
          const academic=kind==="university";
          const cornice=Math.min(.65,height*.1);
          const surface=academic ? universityRoof : roof;
          buildingVolume(shape,height-cornice,0,surface,campusGlass);
          buildingVolume(shape,cornice,height-cornice,surface,campusTrim);
          if(height>6) campusFacade(outline,height*.042,facadeDetails,academic);
          if(academic) continue;
        } else if(campus && kind==="bridge"){
          const enclosure=Math.min(2.4,height);
          buildingVolume(shape,enclosure,height-enclosure,campusTrim,campusGlass);
        } else {
          buildingVolume(shape,height,0,roof,facade);
        }
        if(height<7) continue;
        for(const ring of [outline,...(holes || [])]) for(let i=0;i<ring.length;i++){
          const a=pointCity(ring[i]),b=pointCity(ring[(i+1)%ring.length]);
          const dx=b.x-a.x,dz=b.z-a.z,span=Math.hypot(dx,dz),columns=Math.min(13,Math.floor(span/.27));
          const floors=Math.floor(height/4);
          if(!columns || !floors) continue;
          for(let f=0;f<floors;f++) for(let c=0;c<columns;c++){
            if((f*11+c*7+i)%9>=5) continue;
            const s=(c+.5)/columns;
            lights.push([a.x+s*dx,(f+.6)*height*.042/floors,a.z+s*dz,-Math.atan2(dz,dx)]);
          }
        }
      }
      const p=new THREE.Object3D();
      for(const [material,parts] of facadeDetails){
        if(!parts.length) continue;
        const mesh=new THREE.InstancedMesh(routeGeometry,material,parts.length);
        for(const [i,[x,y,z,angle,w,h,d]] of parts.entries()){
          p.scale.set(w,h,d);p.position.set(x,y,z);p.rotation.y=angle;p.updateMatrix();
          mesh.setMatrixAt(i,p.matrix);
        }
        graph.add(mesh);
      }
      if(lights.length){
        const windows=new THREE.InstancedMesh(routeGeometry,cityWindows,lights.length);
        p.scale.set(.115,.073,.04);
        for(const [i,[x,y,z,angle]] of lights.entries()){
          p.position.set(x,y,z);p.rotation.y=angle;p.updateMatrix();windows.setMatrixAt(i,p.matrix);
        }
        graph.add(windows);
      }
    }
    function parkingSpaces(roads,buildings,point) {
      const rowWidth=city ? .30 : .46, rowGap=city ? .44 : .64;
      const clearance=city ? .21 : .33, step=city ? .24 : .40;
      const angle=.18-Math.PI/6;
      const nearby=roads.filter(({a,b,half})=>{
        const limit=step*26+half+clearance+rowWidth;
        return point.x>=Math.min(a.x,b.x)-limit && point.x<=Math.max(a.x,b.x)+limit &&
          point.z>=Math.min(a.z,b.z)-limit && point.z<=Math.max(a.z,b.z)+limit;
      });
      const besideRoad=p=>nearby.some(({a,b,half})=>{
        const dx=b.x-a.x,dz=b.z-a.z, lengthSquared=dx*dx+dz*dz;
        const t=lengthSquared ? clamp(((p.x-a.x)*dx+(p.z-a.z)*dz)/lengthSquared,0,1) : 0;
        return Math.hypot(p.x-a.x-dx*t,p.z-a.z-dz*t)<half+clearance;
      });
      const insideBuilding=p=>buildings.some(({ring,left,right,top,bottom})=>{
        if(p.x<left || p.x>right || p.z<top || p.z>bottom) return false;
        let inside=false;
        for(let i=0,j=ring.length-1;i<ring.length;j=i++){
          const a=ring[i], b=ring[j];
          if((a.z>p.z)!==(b.z>p.z) && p.x<(b.x-a.x)*(p.z-a.z)/(b.z-a.z)+a.x) inside=!inside;
        }
        return inside;
      });
      for(let radius=1;radius<=26;radius++){
        for(let direction=0;direction<16;direction++){
          const theta=direction*Math.PI/8;
          const x=point.x+Math.cos(theta)*radius*step, z=point.z+Math.sin(theta)*radius*step;
          const spaces=Array.from({length:6},(_,i)=>({
            x:x+(i%3-1)*rowWidth,z:z+(Math.floor(i/3)-.5)*rowGap,
            y:city ? .081 : .17,angle,scale:city ? .42 : .67,
          }));
          if(spaces.every(p=>!besideRoad(p) && !insideBuilding(p))) return spaces;
        }
      }
      return [];
    }
    function makeStation(station,roads,buildings) {
      const roadPoint=positions.get(station.node_id);
      let point=roadPoint;
      if(city && Array.isArray(station.point)){
        const poi=pointCity(station.point), dx=poi.x-roadPoint.x,dz=poi.z-roadPoint.z;
        const shift=Math.min(1,.28/(Math.hypot(dx,dz)||1));
        point={x:roadPoint.x+dx*shift,z:roadPoint.z+dz*shift};
      }
      const tag=document.createElement("span"), number=document.createElement("strong");
      tag.className="station-label";
      tag.textContent=station.label || station.name || station.id;
      tag.append(number);
      tags.append(tag);
      return {tag,number,station,point,parking:parkingSpaces(roads,buildings,point)};
    }
    function makeVan(state,i,sim) {
      const rig=assets ? DispatchAssets.vanClone(assets.van) : null;
      const m=new THREE.Group(), paint=rig ? null : new THREE.MeshLambertMaterial({color:vanColors[i]});
      if(rig) {
        rig.model.scale.setScalar(city ? .36 : .63);
        m.add(rig.model);
      } else meshBox(m,1.1,.65,2.2,0,.37,0,paint);
      const first=state.stops.slice(state.index).find(stop=>stop.edge_ids.length)?.edge_ids[0];
      const facing=state.traversal?.edge || (first && sim.idx.edges.get(first)) || state.lastTraversal?.edge;
      if(facing) m.rotation.y=heading(positions.get(facing.from),positions.get(facing.to));
      graph.add(m);
      const tag=document.createElement("span"), dot=document.createElement("i"), value=document.createElement("b");
      tag.className="truck-label";
      tag.style.setProperty("--van",vanColor(i));
      tag.append(dot,value);
      tags.append(tag);
      return {tag,value,state,m,rig,paint,previous:null,previousMinute:0,spin:0,speed:0,
        steer:0,pitch:0,roll:0,hazardPhase:null,hazardStarted:0,hazardIntensity:0};
    }
    function setAssets(ready) {
      assets=ready;
      for(const source of [assets.van,assets.scooter])
        source.traverse(o=>{if(o.geometry) assetGeometries.add(o.geometry);});
    }
    function setup(input, sim, cityMap=null, keepCamera=false) {
      if(graph){
        graph.traverse(obj=>{
          if(obj.geometry && obj.geometry!==routeGeometry && !assetGeometries.has(obj.geometry)) obj.geometry.dispose();
          if(obj.isInstancedMesh) obj.dispose();
        });
        for (const van of vans){van.paint?.dispose();van.rig?.dispose();}
        scooterPool?.dispose();
        scene.remove(graph);
      }
      graph=new THREE.Group();
      scene.add(graph);
      current=input;
      currentRouter=sim.router;
      city=cityMap;
      const popov=city?.buildings.find(b=>b[2]==="landmark-popov");
      popovCenter=popov ? pointCity(popov[0].reduce((center,p)=>
        [center[0]+p[0]/popov[0].length,center[1]+p[1]/popov[0].length],[0,0])) : null;
      positions=city ? new Map(input.nodes.map(n=>[n.id,pointCity([n.x_km*1000,-n.y_km*1000])]))
        : layout(input.nodes,input.edges);
      tags.replaceChildren();
      const parkingNodes=new Set(input.stations.map(s=>s.node_id));
      let parkingRoads=[];
      if(city){
        benchmarkArms.clear();
        buildCity();
        for(const [path,kind] of city.roads){
          if(!kind) continue;
          const points=path.map(pointCity), half=kind===2 ? .268 : .173;
          for(let i=1;i<points.length;i++) parkingRoads.push({a:points[i-1],b:points[i],half});
        }
      }
      else {
        buildPlatform();
        parkingRoads=buildBenchmarkRoads(input,parkingNodes);
      }
      const buildings=city ? city.buildings.map(([outline])=>{
        const ring=outline.map(pointCity), x=ring.map(p=>p.x), z=ring.map(p=>p.z);
        return {ring,left:Math.min(...x),right:Math.max(...x),top:Math.min(...z),bottom:Math.max(...z)};
      }) : [];
      markers=input.stations.map(station=>makeStation(station,parkingRoads,buildings));
      junctions=input.nodes.length<=24 ? input.nodes.filter(n=>!parkingNodes.has(n.id)).map(node=>{
        const tag=document.createElement("span");
        tag.className="node-label";tag.textContent=node.id;tags.append(tag);
        return {tag,point:positions.get(node.id)};
      }) : [];
      vans=sim.states.map((state,i)=>makeVan(state,i,sim));
      scooterPool=assets?DispatchAssets.scooterPool(assets.scooter,graph,Math.max(1,markers.length*6)):null;
      parkingKey="";
      routesGroup=new THREE.Group();blockGroup=new THREE.Group();graph.add(routesGroup,blockGroup);
      roadHighlight=meshBox(graph,1,.04,1,0,0,0,selectedRoadMat);
      roadHighlight.visible=false;
      for(const [i,van] of vans.entries()){
        van.trail=new THREE.Mesh(new THREE.BufferGeometry(),laneMat[i]);
        van.trail.frustumCulled=false;
        van.trail.visible=false;
        routesGroup.add(van.trail);
      }
      lastRoads="";lastRouteFrame="";lastLight="";dirty=true;
      if(!keepCamera){following=null;nav.fit();}
    }
    let lastRouteFrame="";
    function appendRoadPath(points,nodes) {
      for(let i=1;i<nodes.length-1;i++){
        const bend=city ? null : corner(nodes[i-1],nodes[i],nodes[i+1]);
        if(bend) points.push(...sampleBend(bend));
        else points.push(nodes[i]);
      }
      if(nodes.length>1) points.push(nodes.at(-1));
    }
    function remainingInk(vans,sim) {
      const key=JSON.stringify([sim.now,sim.router.closed.size,...sim.states.map(s=>[s.index,s.traversal?.edge.id,s.finished])]);
      if(lastRouteFrame===key) return;
      lastRouteFrame=key;
      for(const [i,v] of vans.entries()){
        const s=v.state, geometry=v.trail.geometry;
        let points=[];
        if(s.traversal){
          const current=pose(v,sim,true);
          points=current.ahead || [];
          appendRoadPath(points,[positions.get(s.traversal.edge.to),
            ...(s.route || []).map(id=>positions.get(sim.idx.edges.get(id).to))]);
        } else if(s.finished===null && s.stops[s.index]) {
          const plan=s.stops[s.index].edge_ids;
          if(plan.length){
            points=[positions.get(s.node)];
            appendRoadPath(points,[points[0],...plan.map(id=>positions.get(sim.idx.edges.get(id).to))]);
          }
        }
        const vertices=[];
        ribbon(points,city ? .15 : .48,city ? .106+i*.012 : .23+i*.035,vertices);
        v.trail.visible=vertices.length>0;
        if(!v.trail.visible) continue;
        let buffer=geometry.getAttribute("position");
        if(!buffer || buffer.array.length<vertices.length){
          if(buffer) geometry.dispose();
          buffer=new THREE.BufferAttribute(new Float32Array(Math.max(144,vertices.length*2)),3);
          buffer.setUsage(THREE.DynamicDrawUsage);
          geometry.setAttribute("position",buffer);
        }
        buffer.array.set(vertices);
        buffer.needsUpdate=true;
        geometry.setDrawRange(0,vertices.length/3);
      }
    }
    function overlay(sim) {
      remainingInk(vans,sim);
      const key=JSON.stringify([...sim.router.closed]);
      if(key===lastRoads) return;
      lastRoads=key;blockGroup.clear();
      const used=new Set();
      for(const id of sim.router.closed){
        const e=sim.idx.edges.get(id),key=roadKey(e.from,e.to);
        if(used.has(key)) continue;used.add(key);
        const arm=benchmarkArms.get(key);
        const a=arm?.a || positions.get(e.from), b=arm?.b || positions.get(e.to);
        segment(blockGroup,a,b,city ? .36 : 1.10,city ? .18 : .16,closedMat);
        const mid={x:(a.x+b.x)/2,z:(a.z+b.z)/2};
        const gate=city?meshBox(blockGroup,.68,.31,.16,mid.x,.32,mid.z,closedMat)
          :meshBox(blockGroup,2,.8,.42,mid.x,.77,mid.z,closedMat);
        gate.rotation.y=Math.atan2(b.x-a.x,b.z-a.z);
      }
    }
    const screen=new THREE.Vector3();
    const coord=(x,y,z)=>{
      screen.set(x,y,z).project(camera);
      return [(screen.x+1)*map.clientWidth/2,(1-screen.y)*map.clientHeight/2];
    };
    function roadEndpoints(road){
      const arm=benchmarkArms.get(roadKey(road.from,road.to));
      return arm ? [arm.a,arm.b] : [positions.get(road.from),positions.get(road.to)];
    }
    function pickRoad(clientX,clientY,roads){
      const rect=canvas.getBoundingClientRect(), x=clientX-rect.left, y=clientY-rect.top;
      let nearest=null, closest=12;
      for(const road of roads){
        if(road.ids.every(id=>currentRouter.closed.has(id))) continue;
        const [a,b]=roadEndpoints(road);
        const [ax,ay]=coord(a.x,0,a.z), [bx,by]=coord(b.x,0,b.z);
        const dx=bx-ax,dy=by-ay, squared=dx*dx+dy*dy;
        if(!squared) continue;
        const t=clamp(((x-ax)*dx+(y-ay)*dy)/squared,0,1);
        const distance=Math.hypot(x-ax-t*dx,y-ay-t*dy);
        if(distance<closest){nearest=road;closest=distance;}
      }
      return nearest;
    }
    function highlightRoad(road){
      if(!roadHighlight) return;
      roadHighlight.visible=Boolean(road);
      if(!road) return;
      const [a,b]=roadEndpoints(road);
      roadHighlight.position.set((a.x+b.x)/2,city?.155:.195,(a.z+b.z)/2);
      roadHighlight.scale.set(city?.32:1.04,.04,length(a,b));
      roadHighlight.rotation.y=heading(a,b);
    }
    function position(tag,x,y,z,shiftX=0,shiftY=0) {
      const projected=coord(x,y,z),left=projected[0]+shiftX,top=projected[1]+shiftY;
      tag.hidden=left<4 || left>map.clientWidth-4 || top<15 || top>map.clientHeight-7;
      tag.style.left=left+"px";tag.style.top=top+"px";
      return [left,top];
    }
    function updateView() {
      if(!dirty) return;
      const {heading:yaw,pitch,zoom}=nav;
      const w=map.clientWidth||1,h=map.clientHeight||1,distance=(city?137:145)/zoom*Math.max(1,h/w);
      camera.aspect=w/h;
      camera.near=Math.max(.4,distance*.15);
      camera.far=distance+475;
      camera.position.set(target.x+Math.sin(yaw)*Math.sin(pitch)*distance,
        Math.cos(pitch)*distance,target.z+Math.cos(yaw)*Math.sin(pitch)*distance);
      camera.up.set(-Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch));
      camera.lookAt(target);camera.updateProjectionMatrix();camera.updateMatrixWorld();
      dirty=false;
    }
    function lighting({blend,night,sunrise,sunset}) {
      const key=[blend,night,sunrise,sunset].join(":");
      if(lastLight===key) return;
      lastLight=key;
      scene.background.copy(mintA).lerp(mintB,blend)
        .lerp(morningSky,sunrise*.7).lerp(eveningSky,sunset*.74);
      scene.fog.color.copy(scene.background);
      materialTint.setRGB(1,1,1).lerp(morningTint,sunrise*.40).lerp(eveningTint,sunset*.40);
      for(const [material,a,b] of themed) material.color.copy(a).lerp(b,blend).multiply(materialTint);
      ambient.intensity=2.2-night*.85;
      sun.color.copy(daylightSun).lerp(morningSun,sunrise).lerp(eveningSun,sunset);
      sun.position.set(-45+sunrise*105-sunset*45,70-50*Math.max(sunrise,sunset),44);
      sun.intensity=1.8-night*1.35;
      cityWindows.color.copy(windowDay).lerp(amber,night);
      campusGlass.emissive.copy(amber);
      campusGlass.emissiveIntensity=night*.17;
      map.dataset.light=String(blend<.47);
    }
    const landmarkLabels=new Set(["muse-of-tech","popov","residential-center"]);
    const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
    const arcAngle=(angle)=>Math.atan2(Math.sin(angle),Math.cos(angle));
    const lerpPoint=(a,b,t)=>({x:a.x+(b.x-a.x)*t,z:a.z+(b.z-a.z)*t});
    const length=(a,b)=>Math.hypot(b.x-a.x,b.z-a.z);
    const heading=(a,b)=>Math.atan2(b.x-a.x,b.z-a.z);
    const smooth=t=>t*t*(3-2*t);
    const turnSpeed=angle=>1-.76*smooth(clamp((Math.abs(angle)-.38)/1.9,0,1));
    function corner(before,at,after) {
      const first=length(before,at), second=length(at,after);
      const angle=arcAngle(heading(at,after)-heading(before,at));
      if(Math.min(first,second)<1e-4 || Math.abs(angle)>2.66) return null;
      const r=Math.min(first*.40,second*.40,city ? .50 : 2.8);
      return {entry:lerpPoint(at,before,r/first),at,exit:lerpPoint(at,after,r/second),r};
    }
    function onCorner(bend,t) {
      const a=lerpPoint(bend.entry,bend.at,t), b=lerpPoint(bend.at,bend.exit,t);
      return {...lerpPoint(a,b,t),yaw:heading(a,b)};
    }
    function pose(van,sim,trace=false) {
      const state=van.state;
      if(!state.traversal) return {...positions.get(state.node),yaw:van.m.rotation.y,curvature:0};
      const leg=state.traversal, pointA=positions.get(leg.edge.from), pointB=positions.get(leg.edge.to);
      const distance=length(pointA,pointB);
      const entering=state.leg.length===1;
      const nextId=state.route?.[0];
      const preceding=state.lastTraversal?.edge?.to===leg.edge.from ? state.lastTraversal.edge : null;
      const upcoming=nextId ? sim.idx.edges.get(nextId) : null;
      const before=preceding && positions.get(preceding.from), after=upcoming && positions.get(upcoming.to);
      const roadYaw=heading(pointA,pointB);
      const startYaw=before ? heading(before,pointA) : roadYaw;
      const entryTurn=arcAngle(roadYaw-startYaw), exitTurn=after ? arcAngle(heading(pointB,after)-roadYaw) : 0;
      const startBend=before && !entering ? corner(before,pointA,pointB) : null;
      const endBend=after ? corner(pointA,pointB,after) : null;
      const {start,end}=sim.visualDelays(state);
      const moveStart=leg.start+start,moveEnd=leg.arrives-end;
      const departureTrace=()=>{
        if(!trace) return undefined;
        return endBend ? [pointA,...sampleBend(endBend)] : [pointA,pointB];
      };
      if(sim.now<moveStart) return {...pointA,yaw:startYaw,curvature:0,braking:true,ahead:departureTrace()};
      if(sim.now>=moveEnd && end) return {...pointB,yaw:roadYaw,curvature:0,braking:true,
        ahead:trace?[pointB]:undefined};
      const fraction=clamp((sim.now-moveStart)/(moveEnd-moveStart),0,1);
      // A sharp reversal, or a departure from a stop, turns while stationary first.
      const pivot=!startBend && before && Math.abs(entryTurn)>.30
        ? clamp(.11+Math.abs(entryTurn)*.095,.14,.42) : 0;
      if(fraction<pivot){
        const q=fraction/pivot;
        return {...pointA,yaw:startYaw+entryTurn*smooth(q),
          curvature:Math.sign(entryTurn)*Math.sin(Math.PI*q)*.68, braking:true, pivoting:true,
          ahead:departureTrace()};
      }
      const u=(fraction-pivot)/(1-pivot);
      const startSlope=startBend?turnSpeed(entryTurn):entering || pivot ? 0 : 1;
      const endSlope=endBend?turnSpeed(exitTurn):0;
      // Hermite progress keeps the same departure/arrival times and lowers the speed at sharp joins.
      const t=clamp(u*(startSlope+u*(3-2*startSlope-endSlope+u*(startSlope+endSlope-2))),0,1);
      function at(fraction) {
        const traveled=distance*fraction;
        if(startBend && traveled<startBend.r) return onCorner(startBend,.5+traveled/(2*startBend.r));
        if(endBend && distance-traveled<endBend.r) return onCorner(endBend,.5-(distance-traveled)/(2*endBend.r));
        return {...lerpPoint(pointA,pointB,fraction),yaw:roadYaw};
      }
      const position=at(t);
      const probe=Math.min(.39,(city ? .24 : 1.18)/(distance||1));
      const ahead=at(Math.min(1,t+probe));
      const behind=at(Math.max(0,t-probe*.36));
      const braking=endSlope<.70 && u>.57 && (!endBend || distance*(1-t)<Math.max(endBend.r*2.7,distance*.3));
      let tracePoints;
      if(trace) {
        tracePoints=[position];
        const samples=startBend || endBend ? 12 : 1;
        for(let i=1;i<=samples;i++) tracePoints.push(at(t+(1-t)*i/samples));
        if(endBend) for(let i=1;i<=5;i++) tracePoints.push(onCorner(endBend,.5+i*.1));
      }
      return {...position,curvature:arcAngle(ahead.yaw-behind.yaw),braking,
        sharpBend:braking && Math.abs(exitTurn)>.85,ahead:tracePoints};
    }
    function moveVan(van,sim,light,dt,realTime) {
      const state=van.state;
      const {x,z,yaw,curvature,braking}=pose(van,sim);
      const travelled=van.previous ? Math.hypot(x-van.previous[0],z-van.previous[1]) : 0;
      const jump=sim.now-van.previousMinute>.45 || travelled>(city ? 2.8 : 10);
      const damp=(current,next,rate)=>current+(next-current)*(1-Math.exp(-dt*rate));
      van.m.rotation.y+=arcAngle(yaw-van.m.rotation.y);
      if(van.rig){
        const measured=jump?0:travelled/Math.max(.012,dt);
        const acceleration=jump?0:measured-van.speed;
        van.speed=jump?0:damp(van.speed,measured,7);
        const targetSteer=jump?0:clamp(curvature*1.85,-.70,.70);
        van.steer=damp(van.steer,targetSteer,22);
        const speedScale=city ? .62 : .94;
        const pitchResponse=-acceleration/speedScale*.33;
        const targetPitch=clamp(braking?Math.max(.038,pitchResponse):pitchResponse,-.16,.19);
        // The GLB faces +Z. Positive steering turns right, and positive roll drops its left side.
        const turnBody=van.steer*.27*clamp(van.speed/speedScale,.26,1);
        van.pitch=damp(van.pitch,targetPitch,10);
        van.roll=damp(van.roll,turnBody,10);
        van.rig.chassis.rotation.set(van.pitch,0,van.roll);
        if(!jump) van.spin=(van.spin+travelled/(city ? .060 : .106))%(Math.PI*2);
        for(const wheel of van.rig.wheels){
          wheel.wheel.rotation.x=wheel.baseRotation+van.spin;
          if(wheel.front) wheel.steering.rotation.y=van.steer;
        }
        van.rig.cargoTint.value=damp(van.rig.cargoTint.value,state.load/state.capacity,7);
        const activity=sim.activity(state), servicing=Boolean(activity);
        const phase=activity ? state.index+":"+activity.kind : null;
        if(phase!==van.hazardPhase){
          van.hazardPhase=phase;
          van.hazardStarted=realTime;
        }
        if(servicing){
          const elapsed=(realTime-van.hazardStarted)%900;
          van.hazardIntensity=smooth(clamp(elapsed/145,0,1))*
            (1-smooth(clamp((elapsed-380)/180,0,1)));
        } else {
          van.hazardIntensity=damp(van.hazardIntensity,0,22);
        }
        const cameraX=camera.position.x-x,cameraZ=camera.position.z-z;
        const facing=(cameraX*Math.sin(van.m.rotation.y)+cameraZ*Math.cos(van.m.rotation.y))/
          (Math.hypot(cameraX,cameraZ)||1);
        van.rig.lights(light.night,van.hazardIntensity,
          servicing || braking || van.pitch>.04 || (state.finished!==null && state.entered.length>0),facing);
      }
      van.previous=[x,z];van.previousMinute=sim.now;
      const level=city ? .083 : .16;
      van.m.position.set(x,level,z);
      van.value.textContent=state.id+" · "+state.load+"/"+state.capacity;
      if(following===state.id) van.tag.hidden=true;
      else position(van.tag,x,level+(city ? .54 : 1),z);
    }
    function draw(sim,light) {
      if(!current) return;
      lighting(light);
      const realTime=performance.now(),dt=clamp((realTime-lastDraw)/1000,0,.10);
      lastDraw=realTime;
      const focused=vans.find(van=>van.state.id===following);
      if(focused) {
        const next=pose(focused,sim);
        const mix=1-Math.exp(-dt*7);
        target.x+=(next.x-target.x)*mix;
        target.z+=(next.z-target.z)*mix;
        dirty=true;
      }
      updateView();overlay(sim);
      const boxes=[];
      const labels=[...markers].sort((a,b)=>(city ? Number(landmarkLabels.has(b.station.id))-Number(landmarkLabels.has(a.station.id)) : 0) ||
        Math.abs(sim.stock.get(b.station.id)-b.station.target)-Math.abs(sim.stock.get(a.station.id)-a.station.target));
      for(const {tag,number,station,point} of labels){
        const n=sim.stock.get(station.id);
        number.textContent=n+" / "+station.target;
        tag.dataset.balance=n<station.target?"need":n>station.target?"spare":"done";
        const height=city ? .68 : 1.1;
        let shiftX=0, shiftY=0;
        if(station.id==="popov" && popovCenter){
          const [px,py]=coord(popovCenter.x,.90,popovCenter.z), [sx,sy]=coord(point.x,height,point.z);
          const dx=sx-px,dy=sy-16-py,distance=Math.hypot(dx,dy)||1;
          const shift=clamp(72-distance,0,45);
          shiftX=dx/distance*shift;shiftY=dy/distance*shift;
        }
        const [x,y]=position(tag,point.x,height,point.z,shiftX,shiftY);
        if(tag.hidden) continue;
        const w=Math.max(42,(station.label || station.name || station.id).length*6+13);
        const shifts=city?[[0,0],[0,-39],[0,38],[w*.62,-18],[-w*.62,-18],[0,-71],[0,71],
          [w*.62,30],[-w*.62,30],[w,-11],[-w,-11]]:[[0,0]];
        const free=shifts.find(([dx,dy])=>{
          const left=x+dx-w/2,right=x+dx+w/2,top=y+dy-35,bottom=y+dy;
          if((dx || dy) && (left<8 || right>map.clientWidth-8 || top<15 || bottom>map.clientHeight-12)) return false;
          return !boxes.some(b=>left<b[2]+3 && right>b[0]-3 && top<b[3]+3 && bottom>b[1]-3);
        });
        if(!free) {tag.hidden=true;continue;}
        const [dx,dy]=free;
        if(dx || dy) position(tag,point.x,height,point.z,shiftX+dx,shiftY+dy);
        boxes.push([x+dx-w/2,y+dy-35,x+dx+w/2,y+dy]);
      }
      for(const {tag,point} of junctions){
        const [x,y]=position(tag,point.x,.5,point.z);
        if(boxes.some(b=>x+8>b[0] && x-8<b[2] && y>b[1] && y-18<b[3])) tag.hidden=true;
      }
      for(const van of vans) moveVan(van,sim,light,dt,realTime);
      updateParking(sim,light.night);
      renderer.render(scene,camera);
    }
    function updateParking(sim,night) {
      if(!scooterPool) return;
      const key=[Math.round(night*25), ...markers.map(m=>sim.stock.get(m.station.id))].join(",");
      if(key===parkingKey) return;
      parkingKey=key;
      const parked=[];
      for(const {parking,station} of markers) {
        const available=sim.stock.get(station.id);
        const fraction=station.target ? available/station.target : available?1:0;
        const visible=Math.min(available,6,Math.ceil(fraction*6));
        parked.push(...parking.slice(0,visible));
      }
      scooterPool.set(parked,night);
      map.dataset.parkedModels=String(parked.length);
    }
    new ResizeObserver(()=>{
      if(!map.clientWidth || !map.clientHeight) return;
      renderer.setSize(map.clientWidth,map.clientHeight,false);dirty=true;
    }).observe(map);
    function follow(id) {
      following=id || null;
      if(!following){nav.fit();return;}
      const driver=vans.find(van=>van.state.id===following);
      if(driver) nav.focus(driver.m.position.x,driver.m.position.z);
    }
    return {setup,setAssets,draw,zoom:nav.zoomBy,fit(){following=null;nav.fit();},follow,pickRoad,highlightRoad};
  }
  root.BenchmarkView={createView,vanColor};
})(globalThis);
