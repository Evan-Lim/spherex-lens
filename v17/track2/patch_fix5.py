s=open("build_patch.py").read()
old='''                    elif abs(f_a) < 0.03 or abs(sg_a) < 1:
                        lab = "catalogued_quiet"; w = 0.0'''
new='''                    elif abs(f_a) + 2 * sc["A"][s] < 0.10:          # confidently below the change threshold
                        lab = "catalogued_quiet"; w = 0.0'''
assert old in s; s=s.replace(old,new)
old='''                    if abs(f_a) < 0.03 and multi_ok:
                        lab, src = "steady", SRC["steady"]
                        w = float(np.clip((0.03 - abs(f_a)) / 0.02, 0.1, 1))'''
new='''                    if abs(f_a) < 0.03 and abs(f_a) + 2 * sc["A"][s] < 0.10 and multi_ok:   # steady AND measured well enough
                        lab, src = "steady", SRC["steady"]
                        w = float(np.clip((0.10 - abs(f_a) - 2 * sc["A"][s]) / 0.05, 0.1, 1))'''
assert old in s; s=s.replace(old,new)
open("build_patch.py","w").write(s); print("ok")
