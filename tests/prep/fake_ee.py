"""Synthetic scalar EE image evaluator; never real imagery or export evidence."""
import numpy as np


class Image:
    def __init__(self, values, masks=None):
        self.v = dict(values)
        self.m = dict(masks or {k:True for k in values})

    def select(self, names, new_names=None):
        names = [names] if isinstance(names,str) else names
        if new_names:
            return Image({new:self.v[old] for old,new in zip(names,new_names)},
                         {new:self.m[old] for old,new in zip(names,new_names)})
        return Image({k:self.v[k] for k in names},{k:self.m[k] for k in names})

    def op(self, other, fn):
        vals = list(other.v.values()) if isinstance(other, Image) else [other]
        masks = list(other.m.values()) if isinstance(other,Image) else [True]
        return Image({k:fn(v,vals[i % len(vals)]) for i,(k,v) in enumerate(self.v.items())},
                     {k:self.m[k] and masks[i % len(masks)] for i,k in enumerate(self.v)})

    def bitwiseAnd(self,x): return self.op(x,lambda a,b:int(a)&int(b))
    def eq(self,x): return self.op(x,lambda a,b:a==b)
    def neq(self,x): return self.op(x,lambda a,b:a!=b)
    def gt(self,x): return self.op(x,lambda a,b:a>b)
    def And(self,x): return self.op(x,lambda a,b:bool(a and b))
    def multiply(self,x): return self.op(x,lambda a,b:a*b)
    def add(self,x): return self.op(x,lambda a,b:a+b)
    def mask(self): return Image(self.m)
    def reduce(self,_): return Image({'reduced':min(self.v.values())})
    def updateMask(self,x):
        vals=list(x.v.values())
        return Image(self.v,{k:self.m[k] and bool(vals[i % len(vals)]) for i,k in enumerate(self.v)})
    def addBands(self,x): return Image({**self.v,**x.v},{**self.m,**x.m})
    def copyProperties(self,*_): return self
    def rename(self,names):
        names=[names] if isinstance(names,str) else names
        return Image(dict(zip(names,self.v.values())),dict(zip(names,self.m.values())))
    def clip(self,*_): return self
    def float(self): return self
    def uint16(self): return self
    def unmask(self,value,*_):
        return Image({k:v if self.m[k] else value for k,v in self.v.items()})


class Collection:
    def __init__(self,images): self.images=images
    def map(self,fn): return Collection([fn(x) for x in self.images])
    def select(self,names): return Collection([x.select(names) for x in self.images])
    def median(self):
        values={k:[x.v[k] for x in self.images if x.m[k]] for k in self.images[0].v}
        return Image({k:np.median(v) if v else 0 for k,v in values.items()},
                     {k:bool(v) for k,v in values.items()})
    def count(self):
        return Image({k:sum(x.m[k] for x in self.images) for k in self.images[0].v})


class EE:
    @staticmethod
    def Image(x): return x
    class Reducer:
        @staticmethod
        def min(): return 'min'
