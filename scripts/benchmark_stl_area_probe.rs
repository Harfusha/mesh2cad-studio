// Benchmark-only prototype: raw pointer inputs are unchecked; do not use as an ABI.
use std::ptr;
#[no_mangle] pub unsafe extern "C" fn stl(p:*const u8,n:usize,out:*mut f64)->i32{
 let mut bad_v=false; let mut bad_n=false; let mut reversed=false;
 for i in 0..n {let q=p.add(i*50);let mut v=[0.0f64;9];let mut normal=[0.0f64;3];
 for (j,x) in v.iter_mut().enumerate(){*x=ptr::read_unaligned(q.add(12+j*4) as *const f32) as f64;bad_v|=!x.is_finite();}
 for (j,x) in normal.iter_mut().enumerate(){*x=ptr::read_unaligned(q.add(j*4) as *const f32) as f64;bad_n|=!x.is_finite();}
 let a=[v[3]-v[0],v[4]-v[1],v[5]-v[2]];let b=[v[6]-v[0],v[7]-v[1],v[8]-v[2]];
 let c=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
 let area=(c[0]*c[0]+c[1]*c[1]+c[2]*c[2]).sqrt()*0.5;
 let nl=(normal[0]*normal[0]+normal[1]*normal[1]+normal[2]*normal[2]).sqrt();
 let dot=normal[0]*c[0]+normal[1]*c[1]+normal[2]*c[2];
 reversed|=nl>1e-6 && area>1e-9 && dot < -1e-6; *out.add(i)=area;
 } if bad_v{1}else if bad_n{2}else if reversed{3}else{0}}
