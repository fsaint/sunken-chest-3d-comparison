#!/bin/sh
# usage: build.sh [view] [size]   -> regenerates chest.sculta, renders work/<view>.png, exports chest.glb
D=/Users/fsaint/git/3d/track_sculta/fable_high
V=${1:-quad}; S=${2:-1024}
mkdir -p $D/work
python3 $D/gen_chest.py > $D/chest.sculta || exit 1
SZ=$S VIEW=$V python3 /Users/fsaint/git/3d/tools/sculta_mcp_eval.py $D/chest.sculta $D/work/$V.png $D/chest.glb > $D/work/log_$V.txt 2>&1
echo $(( $(cat $D/work/iters 2>/dev/null || echo 0) + 1 )) > $D/work/iters
grep -E "^(OK|ERR|ISERROR)" $D/work/log_$V.txt | head -5
grep -E "WT=|NM=" $D/work/log_$V.txt | grep -vE "WT=ok NM=0" | head
grep -c "WT=ok NM=0" $D/work/log_$V.txt
