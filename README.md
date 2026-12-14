Guía completa de despliegue y pruebas (Nuclora5G + Núcleo 5G Normal)1. Requisitos y versiones de Ubuntu válidasSistema operativo: Ubuntu 22.04 LTS (Jammy Jellyfish) o Ubuntu 24.04 LTS (Noble Numbat) en arquitectura x86_64 (64-bit). El proyecto requiere Ubuntu 22.04 LTS o superior; ambas ediciones LTS ofrecen compatibilidad directa con Docker Engine y con las imágenes oficiales de OpenAirInterface (OAI).   Hardware recomendado para ejecutar ambos núcleos en paralelo: CPU multicore (x86_64), al menos 4 GB de RAM (8 GB recomendados si ambos stacks corren simultáneamente) y 10 GB libres en disco para las imágenes Docker. El consumo propio de Nuclora5G es muy reducido (requisitos mínimos de 1 núcleo, 2 GB de RAM y 500 MB de disco).   2. Preparación del sistema anfitrión (Docker y red)Instala las herramientas base, Docker Engine oficial con Docker Compose v2 (evitando la versión Snap) y activa el reenvío IP necesario para el plano de usuario 5G:Bashsudo apt update && sudo apt install -y git curl tmux python3-cryptography python3-paho-mqtt

# Instalar Docker Engine oficial + Docker Compose v2
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"

# Activar IP forwarding (requerido por OAI CN5G)
echo "net.ipv4.conf.all.forwarding=1" | sudo tee /etc/sysctl.d/99-5gcore.conf
sudo sysctl --system
Cierra sesión y vuelve a abrir terminal para que el grupo docker aplique de forma permanente sin necesitar sudo. Verifica con docker compose version.3. Arquitectura de aislamiento (Normal vs. Integrado)Para poder comparar ambos entornos sin máquinas virtuales ni conflictos de red o contenedores, cada despliegue tiene su propia carpeta, su propio COMPOSE_PROJECT_NAME, prefijo de contenedores y subred Docker independiente:ParámetroNúcleo 5G NormalNúcleo 5G Integrado (Nuclora5G)Directorio~/5g-normal~/5g-integradoProyecto Compose (.env)5g-normal5g-integradoNombres de contenedoresoai-*, mysqlnuclora-*, nuclora-mosquittoRed Docker bridgedemo-oai-public-netnuclora-public-netSubred IPv4192.168.70.128/26192.168.71.128/264. Despliegue del Núcleo 5G Normal (~/5g-normal)Utiliza el repositorio oficial de OAI CN5G (oai-cn5g-fed), que despliega los 7 componentes 5G Standalone requeridos (NRF, AMF, AUSF, SMF, UPF, UDM, UDR) junto con MySQL y ext-dn:   Bashmkdir -p ~/5g-normal && cd ~/5g-normal
git clone https://github.com/openairinterface/oai-cn5g-fed.git
cd oai-cn5g-fed/docker-compose

# Fijar nombre de proyecto aislado
echo "COMPOSE_PROJECT_NAME=5g-normal" > .env

# Levantar el núcleo normal y verificar estado
docker compose -f docker-compose-basic-nrf.yaml up -d
docker ps --format "table {{.Names}}\t{{.Status}}"
5. Despliegue del Núcleo 5G Integrado + Mosquitto (~/5g-integrado)5.1. Crear el núcleo OAI aisladoBashcp -r ~/5g-normal ~/5g-integrado
cd ~/5g-integrado/oai-cn5g-fed/docker-compose
cp docker-compose-basic-nrf.yaml docker-compose-nuclora.yaml

# Fijar nombre de proyecto independiente
echo "COMPOSE_PROJECT_NAME=5g-integrado" > .env

# Renombrar contenedores y aislar puente de red y subred
sed -i 's/container_name: "oai-/container_name: "nuclora-/g; s/container_name: oai-/container_name: nuclora-/g' docker-compose-nuclora.yaml
sed -i 's/container_name: "mysql"/container_name: "nuclora-mysql"/g; s/container_name: mysql/container_name: nuclora-mysql/g' docker-compose-nuclora.yaml
sed -i 's/demo-oai-public-net/nuclora-public-net/g; s/demo-oai/demo-nuclora/g' docker-compose-nuclora.yaml
sed -i 's/192\.168\.70\./192.168.71./g' docker-compose-nuclora.yaml

# Levantar los contenedores base del núcleo integrado
docker compose -f docker-compose-nuclora.yaml up -d
5.2. Desplegar el bróker MQTT local (Eclipse Mosquitto)Permite realizar pruebas de laboratorio sin hardware LoRaWAN ni cuenta en TTN, quedando accesible como nuclora-mosquitto:1883 dentro de Docker y como 127.0.0.1:1883 en el host:Bashmkdir -p ~/5g-integrado/mosquitto && cd ~/5g-integrado/mosquitto

cat << 'EOF' > mosquitto.conf
listener 1883
allow_anonymous true
EOF

cat << 'EOF' > docker-compose.yaml
services:
  mosquitto:
    image: eclipse-mosquitto:2
    container_name: nuclora-mosquitto
    ports:
      - "1883:1883"
    volumes:
      - ./mosquitto.conf:/mosquitto/config/mosquitto.conf:ro
    networks:
      - nuclora-public-net

networks:
  nuclora-public-net:
    external: true
EOF

docker compose up -d
5.3. Clonar, parchear e instalar Nuclora5G en los contenedoresClona el repositorio oficial y aplica los tres ajustes necesarios para el despliegue contenerizado con bróker local (resolución de nombres nuclora-*, corrección de firma en connection_handler_UDR.py e instalación de python3-cryptography también en AUSF):   Bashcd ~/5g-integrado
git clone https://github.com/teslardterra/proyecto-nuclora5g.git

RUTA=~/5g-integrado/proyecto-nuclora5g/despliegue-contenerizado

# 1. Apuntar nombres de contenedor a nuclora-* en todos los scripts
sed -i 's/contenedor-/nuclora-/g' "$RUTA"/*/*.py

# 2. Corregir la firma de handle_client en UDR (igualándola al despliegue no contenerizado)
sed -i 's/def handle_client(conn, addr):/def handle_client(conn, addr, addresses):/' "$RUTA/UDR/connection_handler_UDR.py"

# 3. Configurar mqtt_ttn_reciver_UPF.py para el bróker local sin credenciales
sed -i 's/^BROKER_URL.*/BROKER_URL = "nuclora-mosquitto"/' "$RUTA/UPF/mqtt_ttn_reciver_UPF.py"
sed -i 's/^BROKER_PORT.*/BROKER_PORT = 1883/' "$RUTA/UPF/mqtt_ttn_reciver_UPF.py"
sed -i 's/^TOPIC.*/TOPIC = "nuclora\/pruebas"/' "$RUTA/UPF/mqtt_ttn_reciver_UPF.py"
sed -i 's/^\([[:space:]]*\)mqtt_client\.username_pw_set/\1# mqtt_client.username_pw_set/' "$RUTA/UPF/mqtt_ttn_reciver_UPF.py"
Copia las 7 carpetas dentro de sus contenedores, instala las dependencias Python y crea las tres bases de datos SQLite (SessionsLoRa.db en SMF; SubscribersLoRa.db y TransmissionsLoRa.db en UDR):   Bash# Copiar scripts a cada contenedor
docker cp "$RUTA/NRF"  nuclora-nrf:/
docker cp "$RUTA/AMF"  nuclora-amf:/
docker cp "$RUTA/AUSF" nuclora-ausf:/
docker cp "$RUTA/SMF"  nuclora-smf:/
docker cp "$RUTA/UPF"  nuclora-upf:/
docker cp "$RUTA/UDM"  nuclora-udm:/
docker cp "$RUTA/UDR"  nuclora-udr:/

# Instalar dependencias y crear bases de datos
for c in nuclora-nrf nuclora-amf nuclora-udm; do
  docker exec -e DEBIAN_FRONTEND=noninteractive "$c" bash -c "apt-get update && apt-get install -y python3"
done

docker exec -e DEBIAN_FRONTEND=noninteractive nuclora-ausf bash -c "apt-get update && apt-get install -y python3 python3-cryptography"
docker exec -e DEBIAN_FRONTEND=noninteractive nuclora-smf  bash -c "apt-get update && apt-get install -y python3 python3-pip python3-cryptography && cd /SMF && python3 create_SessionsLoRa_db.py"
docker exec -e DEBIAN_FRONTEND=noninteractive nuclora-udr  bash -c "apt-get update && apt-get install -y python3 python3-pip python3-cryptography && (pip install pycryptodome --break-system-packages || pip install pycryptodome) && cd /UDR && python3 create_SubscribersLoRa_db.py && python3 create_TransmissionsLoRa_db.py"
docker exec -e DEBIAN_FRONTEND=noninteractive nuclora-upf  bash -c "apt-get update && apt-get install -y python3 python3-paho-mqtt"
Registra un dispositivo de prueba en SubscribersLoRa.db (tabla SuscribersLoRa):   Bashdocker exec nuclora-udr python3 -c '
import sqlite3
conn = sqlite3.connect("/UDR/SubscribersLoRa.db")
conn.execute(
    "INSERT OR REPLACE INTO SuscribersLoRa (DeviceID, PSK, SessionDuration) VALUES (?, ?, ?)",
    (bytes.fromhex("010203"), bytes.fromhex("00112233445566778899aabbccddeeff"), 5)
)
conn.commit()
conn.close()
'
6. Lanzador automático de los 8 procesos con tmuxEl sistema integrado requiere mantener 8 procesos Python en ejecución simultánea (uno por NF y dos en el UPF). Crea el script ~/5g-integrado/arrancar-nuclora.sh:   Bashcat << 'EOF' > ~/5g-integrado/arrancar-nuclora.sh
#!/bin/bash
SESSION="nuclora"

tmux kill-session -t $SESSION 2>/dev/null

tmux new-session -d -s $SESSION -n "NRF"   "docker exec -it nuclora-nrf  bash -c 'cd /NRF  && python3 server_NRF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "AMF"   "docker exec -it nuclora-amf  bash -c 'cd /AMF  && python3 server_AMF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "AUSF"  "docker exec -it nuclora-ausf bash -c 'cd /AUSF && python3 server_AUSF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "SMF"   "docker exec -it nuclora-smf  bash -c 'cd /SMF  && python3 server_SMF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UDM"   "docker exec -it nuclora-udm  bash -c 'cd /UDM  && python3 server_UDM.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UDR"   "docker exec -it nuclora-udr  bash -c 'cd /UDR  && python3 server_UDR.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UPF-1" "docker exec -it nuclora-upf  bash -c 'cd /UPF  && python3 server_UPF.py; exec bash' || exec bash"
tmux new-window -t $SESSION     -n "UPF-2" "docker exec -it nuclora-upf  bash -c 'cd /UPF  && python3 mqtt_ttn_reciver_UPF.py; exec bash' || exec bash"

tmux attach -t $SESSION
EOF
chmod +x ~/5g-integrado/arrancar-nuclora.sh
7. Guía rápida de tmuxDentro de la sesión nuclora (abierta con ~/5g-integrado/arrancar-nuclora.sh), todos los atajos comienzan pulsando Ctrl + B, soltando ambas teclas, y pulsando después la tecla de acción:AcciónAtajo / ComandoIr directamente a una ventana (0=NRF ... 7=UPF-2)Ctrl+B luego 0 a 7Pasar a la ventana siguiente / anteriorCtrl+B luego n / pVer lista interactiva de todas las ventanasCtrl+B luego wHacer scroll hacia arriba en los logs (q para salir)Ctrl+B luego [ (usar flechas / RePág)Salir dejando los 8 procesos corriendo en segundo planoCtrl+B luego dVolver a entrar a los logs en vivotmux attach -t nucloraListar sesiones activastmux lsDetener los 8 procesos Python de golpetmux kill-session -t nucloraReiniciar solo un proceso (ej. UDR)Entrar en su pestaña → Ctrl+C → python3 server_UDR.py8. Cómo arrancar, parar y alternar cada núcleoRegla crítica: Usa siempre stop y start en el núcleo integrado (nunca down), a menos que ya hayas guardado tus imágenes en GHCR. Ejecutar down destruye los contenedores y elimina las carpetas copiadas y paquetes instalados dentro de ellos.Núcleo 5G Normal (~/5g-normal)Bash# Arrancar
cd ~/5g-normal/oai-cn5g-fed/docker-compose && docker compose -f docker-compose-basic-nrf.yaml start

# Parar
cd ~/5g-normal/oai-cn5g-fed/docker-compose && docker compose -f docker-compose-basic-nrf.yaml stop
Núcleo 5G Integrado + Mosquitto + Nuclora5G (~/5g-integrado)Bash# Arrancar todo el entorno integrado
cd ~/5g-integrado/oai-cn5g-fed/docker-compose && docker compose -f docker-compose-nuclora.yaml start
cd ~/5g-integrado/mosquitto && docker compose start
~/5g-integrado/arrancar-nuclora.sh

# Parar todo el entorno integrado
tmux kill-session -t nuclora 2>/dev/null
cd ~/5g-integrado/mosquitto && docker compose stop
cd ~/5g-integrado/oai-cn5g-fed/docker-compose && docker compose -f docker-compose-nuclora.yaml stop
(Gracias al aislamiento por COMPOSE_PROJECT_NAME y subredes, ambos núcleos pueden estar arrancados simultáneamente sin interferirse).9. Suite de pruebas automatizadas (suite_pruebas.py)El script interactivo ~/5g-integrado/suite_pruebas.py automatiza la validación de todos los escenarios del protocolo y la comparativa de recursos:Bashpython3 ~/5g-integrado/suite_pruebas.py
Pruebas funcionales (opciones 1–9): Valida con veredicto automático PASS/FAIL la autenticación exitosa, fallo en primer nivel (AMF/UDR), fallo en segundo nivel (AUSF/HICC), envío de datos con sesión abierta, rechazo sin sesión, recuperación ante pérdida de paquetes dentro de rango, descarte fuera de rango y cierre automático de sesión al alcanzar SessionDuration.   Estrés y latencia (opción 10): Envía un lote configurable de mensajes abriendo y cerrando sesiones automáticamente, midiendo latencia media/mín/máx de autenticación, de datos y tasa de mensajes por segundo.Comparativa de recursos (opción 11): Mide CPU%, RAM (MiB) y tráfico de red mediante docker stats comparando los contenedores oai-* frente a nuclora-* (con y sin Mosquitto), guardando los resultados junto al script en comparativa_recursos.json.10. Comandos útiles de diagnóstico y operaciónEstado y recursos de los contenedoresBash# Ver todos los contenedores y su estado de salud
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Networks}}"

# Monitorizar consumo de CPU y RAM en tiempo real
docker stats --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}"
Consultar las 3 bases de datos SQLite de Nuclora5GBash# Suscriptores registrados (UDR)
docker exec nuclora-udr python3 -c 'import sqlite3; c=sqlite3.connect("/UDR/SubscribersLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), hex(PSK), SessionDuration, Registered_at FROM SuscribersLoRa").fetchall())'

# Sesiones activas (SMF)
docker exec nuclora-smf python3 -c 'import sqlite3; c=sqlite3.connect("/SMF/SessionsLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), hex(SessionNonce), hex(DerivationNonce), SessionDuration, SessionCounter FROM SessionsLoRa").fetchall())'

# Transmisiones descifradas almacenadas (UDR)
docker exec nuclora-udr python3 -c 'import sqlite3; c=sqlite3.connect("/UDR/TransmissionsLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), Received_at, Received_data, hex(Data_type) FROM TransmissionsLoRa").fetchall())'
Diagnóstico de red interna y bróker MQTTBash# Comprobar resolución DNS entre componentes del núcleo integrado
docker exec nuclora-smf python3 -c 'import socket; print("nuclora-nrf ->", socket.gethostbyname("nuclora-nrf"))'

# Escuchar en vivo todos los mensajes que entran por el bróker Mosquitto local
docker exec -it nuclora-mosquitto mosquitto_sub -h localhost -p 1883 -t "nuclora/pruebas" -v

# Publicar un mensaje manual de prueba al bróker local
docker exec nuclora-mosquitto mosquitto_pub -h localhost -p 1883 -t "nuclora/pruebas" -m '{"uplink_message": {"frm_payload": "<BASE64>"}}'

# Ver logs del propio núcleo OAI (plano 5G nativo, ej. AMF o UPF)
docker logs --tail 50 nuclora-amf
docker logs --tail 50 nuclora-upf
