"""Make the golden numbers in sculta/crates/sculta-core/src/bake/tests.rs.  mikk_golden.py <library>
Build the library first: tools/mikktspace/build.sh <library> (cc -O2 -ffp-contract=off -DNDEBUG -dynamiclib)."""
import sys
import ctypes,numpy as np,zlib,struct
lib=ctypes.CDLL(sys.argv[1]); r=np.random.default_rng(3)
nv,nt=9,16; P=r.integers(-2,3,(nv,3)).astype('f4'); N=r.integers(-2,3,(nv,3)).astype('f4'); N[abs(N).sum(1)==0]=[0,0,1]; N/=np.linalg.norm(N,axis=1,keepdims=True); U=(r.integers(0,5,(nv,2))/4).astype('f4'); F=r.integers(0,nv,(nt,3)); P[8]=P[7]
O=np.zeros((nt,3,4),'f4'); g=lambda x:np.ascontiguousarray(x,'f4').ctypes.data_as(ctypes.POINTER(ctypes.c_float)); a,b,c=[np.ascontiguousarray(x[F]) for x in(P,N,U)]; assert lib.run(nt,g(a),g(b),g(c),O.ctypes.data_as(ctypes.POINTER(ctypes.c_float)))
h=lambda A:', '.join(f'0x{v:08x}' for v in np.ascontiguousarray(A,'<f4').view('<u4').ravel())
print('    const FACES: [[usize; 3]; 16] = %s;'%[list(map(int,f)) for f in F]); 
print('    // Position, normal and UV of each vertex, as bits.'); print('    const VERTICES: [[u32; 8]; 9] = [%s];'%', '.join('['+h(v)+']' for v in np.c_[P,N,U])); print('    const EXPECTED: [[u32; 4]; 48] = [%s];'%', '.join('['+h(v)+']' for v in O.reshape(-1,4)))
w=ht=24; im=np.zeros((ht,w,4),'u1'); im[...,0]=np.arange(w)*9; im[...,1]=(np.arange(ht)*7)[:,None]; im[...,2]=(np.arange(w)[None]*np.arange(ht)[:,None])%251; im[...,3]=255
rows=b''
for y in range(ht):
    cur=im[y].ravel().astype(int); pr=im[y-1].ravel().astype(int) if y else cur*0; f=y%5; L=np.r_[[0]*4,cur[:-4]]; UL=np.r_[[0]*4,pr[:-4]]
    pa=abs(pr-UL);pb=abs(L-UL);pc=abs(L+pr-2*UL); pp=np.where((pa<=pb)&(pa<=pc),L,np.where(pb<=pc,pr,UL)); q=[0*cur,L,pr,(L+pr)//2,pp][f]; rows+=bytes([f])+((cur-q)%256).astype('u1').tobytes()
z=zlib.compress(rows,9); assert (z[2]>>1)&3==2; ch=lambda t,d:struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
png=b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',struct.pack('>IIBBBBB',w,ht,8,6,0,0,0))+ch(b'IDAT',z)+ch(b'IEND',b''); print('    const PNG: &[u8] = &%s;'%list(png))
