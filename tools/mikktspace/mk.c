#include "mikktspace.h"
#include <string.h>
typedef struct{int n;const float*p,*nn,*uv;float*t;}D;
#define U ((D*)c->m_pUserData)
static int nf(const SMikkTSpaceContext*c){return U->n;} static int nv(const SMikkTSpaceContext*c,const int f){return 3;}
static void gp(const SMikkTSpaceContext*c,float o[],const int f,const int v){memcpy(o,U->p+9*f+3*v,12);}
static void gn(const SMikkTSpaceContext*c,float o[],const int f,const int v){memcpy(o,U->nn+9*f+3*v,12);}
static void gt(const SMikkTSpaceContext*c,float o[],const int f,const int v){memcpy(o,U->uv+6*f+2*v,8);}
static void st(const SMikkTSpaceContext*c,const float t[],const float s,const int f,const int v){float*o=U->t+12*f+4*v;memcpy(o,t,12);o[3]=s;}
int run(int n,const float*p,const float*nn,const float*uv,float*t){D d={n,p,nn,uv,t};SMikkTSpaceInterface i={0};i.m_getNumFaces=nf;i.m_getNumVerticesOfFace=nv;i.m_getPosition=gp;i.m_getNormal=gn;i.m_getTexCoord=gt;i.m_setTSpaceBasic=st;SMikkTSpaceContext c={&i,&d};return genTangSpaceDefault(&c);}
