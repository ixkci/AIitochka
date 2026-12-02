(function (root) {
  "use strict";
  function parse(loader, encoded) {
    const bytes=Uint8Array.from(atob(encoded),char=>char.charCodeAt(0));
    return new Promise((resolve,reject)=>loader.parse(bytes.buffer,"",result=>resolve(result.scene),reject));
  }
  async function load() {
    const input=root.DispatchModels;
    const loader=new AssetGLTFLoader();
    const [van,scooter]=await Promise.all([parse(loader,input["Van.glb"]),parse(loader,input["Scooter.glb"])]);
    return {van,scooter};
  }
  function matsUnder(obj) {
    const result=[];
    obj?.traverse(child=>{
      if(child.isMesh) result.push(...(Array.isArray(child.material)?child.material:[child.material]));
    });
    return [...new Set(result)].filter(m=>m.emissive && m.emissiveIntensity>0);
  }

  let haloTexture;
  function glowTexture() {
    if(haloTexture) return haloTexture;
    const side=64, rgba=new Uint8Array(side*side*4);
    for(let i=0;i<side*side;i++){
      const x=(i%side+.5)*2/side-1, y=(Math.floor(i/side)+.5)*2/side-1;
      const squared=x*x+y*y, edge=Math.max(0,1-squared);
      rgba.set([255,255,255,Math.round(255*Math.exp(-3.9*squared)*edge*edge)],i*4);
    }
    haloTexture=new THREE.DataTexture(rgba,side,side);
    haloTexture.magFilter=THREE.LinearFilter;
    haloTexture.minFilter=THREE.LinearFilter;
    haloTexture.needsUpdate=true;
    return haloTexture;
  }

  function lampHalos(model, reference, name, x, y, z, diameter) {
    if(!reference) return [];
    return [-1,1].map(side=>{
      const material=new THREE.SpriteMaterial({
        map:glowTexture(), color:reference.emissive, blending:THREE.AdditiveBlending,
        transparent:true, depthWrite:false, toneMapped:false, opacity:0,
      });
      const sprite=new THREE.Sprite(material);
      sprite.name=name;
      sprite.position.set(side*x,y,z);
      sprite.scale.setScalar(diameter);
      model.add(sprite);
      return sprite;
    });
  }

  function vanClone(source) {
    const model=source.clone(true);
    const cloned=new Map();
    const clone=m=>{
      if(!cloned.has(m)) cloned.set(m,m.clone());
      return cloned.get(m);
    };
    model.traverse(o=>{
      if(o.isMesh) o.material=Array.isArray(o.material)?o.material.map(clone):clone(o.material);
    });
    const chassis=new THREE.Group();
    chassis.name="Suspension";
    chassis.position.y=.33;
    model.add(chassis);
    for(const name of ["Body","headlights","tailights","hazard"]) {
      const part=model.getObjectByName(name);
      if(part) { chassis.add(part);part.position.y-=chassis.position.y; }
    }
    const wheels=["FL","FR","RL","RR"].flatMap((name,i)=>{
      const wheel=model.getObjectByName(name);
      if(!wheel) return [];
      const steering=new THREE.Group();
      steering.name="Steering_"+name;
      steering.position.copy(wheel.position);
      wheel.parent.add(steering);
      steering.add(wheel);
      wheel.position.set(0,0,0);
      return [{steering,wheel,front:i<2,baseRotation:wheel.rotation.x}];
    });
    const cargoTint={value:0};
    const paint=new Set();
    for(const part of [model.getObjectByName("Body"),...wheels.map(w=>w.wheel)]) part?.traverse(o=>{
      if(o.isMesh) for(const material of Array.isArray(o.material)?o.material:[o.material]) paint.add(material);
    });
    for(const material of paint) {
      material.onBeforeCompile=shader=>{
        shader.uniforms.cargoTint=cargoTint;
        shader.uniforms.emptyPaint={value:new THREE.Color("#f6f7f9")};
        shader.uniforms.fullPaint={value:new THREE.Color("#ffbf24")};
        shader.fragmentShader=shader.fragmentShader
          .replace("#include <common>","#include <common>\nuniform float cargoTint;\nuniform vec3 emptyPaint;\nuniform vec3 fullPaint;")
          .replace("#include <color_fragment>",`#include <color_fragment>
            float warmth = smoothstep(0.10, 0.33, diffuseColor.r - diffuseColor.b);
            float yellow = smoothstep(0.035, 0.17, diffuseColor.g - diffuseColor.b);
            vec3 cargoPaint = mix(emptyPaint, fullPaint, cargoTint);
            diffuseColor.rgb = mix(diffuseColor.rgb, cargoPaint, warmth * yellow);`);
      };
      material.customProgramCacheKey=()=>"white-to-yellow-cargo-tint";
    }
    const headlights=matsUnder(model.getObjectByName("headlights"));
    const tail=matsUnder(model.getObjectByName("tailights"));
    const blink=matsUnder(model.getObjectByName("hazard"));
    const standard=new Map([...headlights,...tail,...blink].map(m=>[m,m.emissiveIntensity]));
    const frontGlow=lampHalos(chassis,headlights[0],"Front white glow",.366,.410-chassis.position.y,1.203,.56);
    const rearGlow=lampHalos(chassis,tail[0],"Rear red glow",.409,.450-chassis.position.y,-1.46,.65);
    const frontSignal=lampHalos(chassis,blink[0],"Front amber hazard glow",.44,.37-chassis.position.y,1.19,.55);
    const rearSignal=lampHalos(chassis,blink[0],"Rear amber hazard glow",.451,.337-chassis.position.y,-1.51,.76);
    const rearLensMaterial=blink[0] ? new THREE.MeshBasicMaterial({
      color:blink[0].emissive,toneMapped:false,transparent:true,opacity:0,depthWrite:false,
    }) : null;
    const rearLensGeometry=rearLensMaterial ? new THREE.BoxGeometry(.135,.076,.031) : null;
    const rearLenses=rearLensGeometry ? [-1,1].map(side=>{
      const lens=new THREE.Mesh(rearLensGeometry,rearLensMaterial);
      lens.name="Rear amber hazard lens";
      lens.position.set(side*.451,.337-chassis.position.y,-1.488);
      lens.visible=false;
      chassis.add(lens);
      return lens;
    }) : [];
    const blinkNode=model.getObjectByName("hazard");
    function lights(night, hazard, braking, facing) {
      for(const m of headlights) m.emissiveIntensity=standard.get(m)*(.19+1.01*night);
      for(const m of tail) m.emissiveIntensity=standard.get(m)*(braking?1.26:.43+.63*night);
      const signalling=hazard>.004;
      for(const m of blink) m.emissiveIntensity=standard.get(m)*1.12*hazard;
      if(blinkNode) blinkNode.visible=signalling;
      const frontFactor=Math.max(0,Math.min(1,(facing+.19)*2));
      const rearFactor=Math.max(0,Math.min(1,(-facing+.25)*2));
      for(const glow of frontGlow) glow.material.opacity=(.13+.44*night)*frontFactor;
      for(const glow of rearGlow) glow.material.opacity=(.25+.39*night+(braking ? .16 : 0))*rearFactor;
      for(const glow of frontSignal) {
        glow.visible=signalling;
        glow.material.opacity=(.59+.24*night)*frontFactor*hazard;
      }
      for(const glow of rearSignal) {
        glow.visible=signalling;
        glow.material.opacity=(.72+.24*night)*rearFactor*hazard;
      }
      if(rearLensMaterial) rearLensMaterial.opacity=hazard;
      for(const lens of rearLenses) lens.visible=signalling;
    }
    return {model,lights,chassis,wheels,cargoTint,dispose(){
      for(const mat of cloned.values()) mat.dispose();
      for(const glow of [...frontGlow,...rearGlow,...frontSignal,...rearSignal]) glow.material.dispose();
      rearLensGeometry?.dispose();
      rearLensMaterial?.dispose();
    }};
  }

  function scooterPool(source,parent,limit) {
    source.updateMatrixWorld(true);
    const objects=[];
    const emissive=[];
    const materials=new Map();
    function clone(mat) {
      if(!materials.has(mat)) {
        const m=mat.clone();
        materials.set(mat,m);
        if(m.emissive && m.emissiveIntensity>0) emissive.push([m,m.emissiveIntensity]);
      }
      return materials.get(mat);
    }
    source.traverse(child=>{
      if(!child.isMesh) return;
      const mat=Array.isArray(child.material)?child.material.map(clone):clone(child.material);
      const pool=new THREE.InstancedMesh(child.geometry,mat,limit);
      pool.count=0;pool.frustumCulled=false;
      pool.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      parent.add(pool);
      objects.push({pool,local:child.matrixWorld.clone()});
    });
    const placement=new THREE.Object3D(), matrix=new THREE.Matrix4();
    function set(positions,night) {
      for(const [index,p] of positions.entries()) {
        placement.position.set(p.x,p.y,p.z);
        placement.rotation.set(0,p.angle,0);
        placement.scale.setScalar(p.scale);
        placement.updateMatrix();
        for(const {pool,local} of objects) pool.setMatrixAt(index,matrix.multiplyMatrices(placement.matrix,local));
      }
      for(const {pool} of objects){pool.count=positions.length;pool.instanceMatrix.needsUpdate=true;}
      for(const [mat,max] of emissive) mat.emissiveIntensity=max*(.17+.91*night);
    }
    return {set,dispose(){for(const mat of materials.values()) mat.dispose();}};
  }

  root.DispatchAssets={load,vanClone,scooterPool};
})(globalThis);
