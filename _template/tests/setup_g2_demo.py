import sys, os, json, shutil, subprocess
root = sys.argv[1]            # RecapStudio folder
sys.path.insert(0, os.path.join(root, "_template"))
import edit_sources as ES
P = os.path.join(root, "Projects", "g2demo")
if os.path.isdir(P): shutil.rmtree(P)
shutil.copytree(os.path.join(root, "_template"), P, ignore=shutil.ignore_patterns("tests", "__pycache__"))
W = os.path.join(root, "demo_media"); os.makedirs(W, exist_ok=True)
def ff(*a): subprocess.run(["ffmpeg","-y","-loglevel","error"]+list(a), check=True)
ff("-f","lavfi","-i","color=c=blue:size=1280x720:rate=30","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","12","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",W+"/mine.mp4")
ff("-f","lavfi","-i","color=c=red:size=1280x720:rate=30","-t","9","-c:v","libx264","-pix_fmt","yuv420p",W+"/clipA.mp4")
ff("-f","lavfi","-i","color=c=green:size=640x480","-frames:v","1",W+"/pic.png")
cfg = json.load(open(P+"/config.json")); cfg.setdefault("edit",{})["enabled"]=True; json.dump(cfg,open(P+"/config.json","w"),indent=2)
m,_ = ES.register(P, W+"/mine.mp4", 30)
ES.transcribe(P, m["id"], hook=lambda a,b,c:[(0.5+i*.4,.8+i*.4,"word%d"%i) for i in range(20)], fps_default=30)
print(m["id"])
