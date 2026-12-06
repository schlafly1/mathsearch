import json,glob,os
from config import A
solved=[];fail=[]
for f in sorted(glob.glob(A+"runs/goedel32b/LRX/*.json")):
    d=json.load(open(f)); (solved if d["solved"] else fail).append(d["id"])
# 5 others: spread, prefer ones qwen LR/LRX solved, then fixed order
pref=[i for i in ["M17","M19","M20","R1","M06","M01","M10","M12","R2","X1"] if i in fail]
print(" ".join(solved+pref[:5]))
