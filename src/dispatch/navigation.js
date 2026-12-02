(function (root) {
  "use strict";
  const radians=(a)=>Math.atan2(Math.sin(a),Math.cos(a));
  const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
  function attach(canvas,map,center,mark,changed) {
    const ring=document.getElementById("compass-ring");
    const view=document.getElementById("view-mode");
    const compass=document.getElementById("compass");
    let heading=.18, homePitch=.62, tilt=homePitch, zoom=1, mode=3;
    let drag=null, dial=null, suppressClick=false;
    const update=()=>{
      if(mark) mark.style.transform="rotate("+heading+"rad)";
      if(view) {
        view.textContent=mode+"D";
        view.setAttribute("aria-label","Switch to "+(mode===2?"3D":"2D")+". Drag up or down to tilt.");
      }
      changed();
    };
    function pitch(value) {
      tilt=clamp(value,0,1.05);
      if(tilt<.04) {mode=2;tilt=0;}
      else {mode=3;homePitch=tilt;}
      update();
    }
    function zoomBy(factor) {
      zoom=clamp(zoom*factor,.48,7);
      changed();
    }
    function fit() {
      center.set(0,0,0);zoom=1;changed();
    }
    function focus(x,z) {
      center.set(x,0,z);zoom=5.8;
      if(mode===3 && tilt<.88) pitch(.88);
      else changed();
    }
    function angle(e) {
      const box=compass.getBoundingClientRect();
      return Math.atan2(e.clientY-box.y-box.height/2,e.clientX-box.x-box.width/2);
    }
    function dialDrag(e) {
      if(!dial || dial.id!==e.pointerId) return;
      const dy=dial.start-e.clientY;
      if(!dial.moved && Math.hypot(e.clientX-dial.x,dy)<4) return;
      dial.moved=true;
      if(dial.kind==="ring") {
        const next=angle(e);heading+=radians(next-dial.angle);dial.angle=next;update();
      } else {
        suppressClick=true;
        if(!dial.direction && dy) dial.direction=Math.sign(dy);
        pitch(dial.pitch+dy*dial.direction*.014);
      }
    }
    if(ring && view) {
      ring.onpointerdown=e=>{
        dial={id:e.pointerId,x:e.clientX,start:e.clientY,angle:angle(e),kind:"ring",moved:false};
        ring.setPointerCapture(e.pointerId);
      };
      view.onpointerdown=e=>{
        suppressClick=false;
        dial={id:e.pointerId,x:e.clientX,start:e.clientY,pitch:tilt,direction:mode===2?0:1,kind:"tilt",moved:false};
        view.setPointerCapture(e.pointerId);
      };
      view.onclick=()=>{
        if(suppressClick){suppressClick=false;return;}
        pitch(mode===2?Math.max(.22,homePitch):0);
      };
      ring.onkeydown=e=>{
        if(!["ArrowLeft","ArrowRight"].includes(e.key)) return;
        e.preventDefault();heading+=e.key==="ArrowLeft"?-.16:.16;update();
      };
      view.onkeydown=e=>{
        if(e.key==="Enter" || e.key===" ") suppressClick=false;
        if(!["ArrowUp","ArrowDown"].includes(e.key)) return;
        e.preventDefault();pitch(tilt+(e.key==="ArrowUp"?.14:-.14));
      };
    }
    canvas.oncontextmenu=e=>e.preventDefault();
    canvas.addEventListener("wheel",e=>{
      e.preventDefault();zoomBy(Math.exp(-clamp(e.deltaY,-150,150)*.0025));
    },{passive:false});
    canvas.onpointerdown=e=>{
      if(e.button>2) return;
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,orbit:e.button===2||e.shiftKey};
      canvas.setPointerCapture(e.pointerId);
    };
    function pan(dx,dy) {
      const unit=118/(Math.max(1,map.clientHeight)*zoom);
      const v=dy/Math.cos(tilt);
      center.x-=unit*(dx*Math.cos(heading)+v*Math.sin(heading));
      center.z+=unit*(dx*Math.sin(heading)-v*Math.cos(heading));
      changed();
    }
    window.addEventListener("pointermove",e=>{
      dialDrag(e);
      if(!drag || drag.id!==e.pointerId) return;
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(drag.orbit){
        heading-=dx*.009;
        pitch(mode===2?Math.abs(dy)*.011:tilt+dy*.008);
      } else pan(dx,dy);
      drag.x=e.clientX;drag.y=e.clientY;
    },true);
    const end=e=>{
      if(drag?.id===e.pointerId) drag=null;
      if(dial?.id===e.pointerId) dial=null;
    };
    window.addEventListener("pointerup",end,true);
    window.addEventListener("pointercancel",end,true);
    map.addEventListener("keydown",e=>{
      if(e.target!==map) return;
      const dirs={ArrowLeft:[36,0],ArrowRight:[-36,0],ArrowUp:[0,36],ArrowDown:[0,-36]};
      if(dirs[e.key]){e.preventDefault();pan(...dirs[e.key]);}
      if(e.key==="+" || e.key==="=") zoomBy(1.23);
      if(e.key==="-") zoomBy(1/1.23);
    });
    update();
    return {get heading(){return heading;},get pitch(){return tilt;},get zoom(){return zoom;},
      zoomBy,fit,focus,rotate(){heading+=.44;update();}};
  }
  root.DispatchNavigation={attach};
})(globalThis);
