#!/bin/bash
if [ "$EUID" -ne 0 ]; then
  exec sudo "$0" "$@"
fi

SESSION="nuclora"
tmux kill-session -t $SESSION 2>/dev/null || true

tmux new-session -d -s $SESSION -n "NRF"   "docker exec -it nuclora-nrf  bash -c 'cd /NRF  && python3 server_NRF.py; exec bash' || exec bash"
sleep 3
tmux new-window -t $SESSION     -n "AMF"   "docker exec -it nuclora-amf  bash -c 'cd /AMF  && python3 server_AMF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "AUSF"  "docker exec -it nuclora-ausf bash -c 'cd /AUSF && python3 server_AUSF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "SMF"   "docker exec -it nuclora-smf  bash -c 'cd /SMF  && python3 server_SMF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UDM"   "docker exec -it nuclora-udm  bash -c 'cd /UDM  && python3 server_UDM.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UDR"   "docker exec -it nuclora-udr  bash -c 'cd /UDR  && python3 server_UDR.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UPF-1" "docker exec -it nuclora-upf  bash -c 'cd /UPF  && python3 server_UPF.py; exec bash' || exec bash"
sleep 1
tmux new-window -t $SESSION     -n "UPF-2" "docker exec -it nuclora-upf  bash -c 'cd /UPF  && python3 mqtt_ttn_reciver_UPF.py; exec bash' || exec bash"

tmux attach -t $SESSION
