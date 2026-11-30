import os, numpy as np, v15 as v12
for cfg in [(3000,2,1,7,True),(1000,2,1,7,True),(10000,2,1,7,True),(3000,1,1,7,True),(3000,2,1,7,False),(300,2,1,7,True)]:
    r, p = v12.stage2(*cfg[:4], use_cnn=cfg[4], seeds=(1,2,3,4,5))
