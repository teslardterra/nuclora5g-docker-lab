# Proyecto Nuclora5G
## Universidad de Oviedo - Cátedra Thin5G

### Trabajo original desarrollado por Dan García Carrillo, Ignacio Rodriguez Larrad y Diego Arias Sal, como parte de un proyecto académico realizado en la Escuela Politécnica de Ingeniería de Gijón, Universidad de Oviedo, con la colaboración de la Cátedra Thin5G.

<p align="center">
  <img src="nuclora5G_logo.png" alt="Mi Logo" width="300">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-blue?style=for-the-badge&logo=python">
  <img src="https://img.shields.io/badge/LoRaWAN-IoT-green?style=for-the-badge&logo=wifi">
  <img src="https://img.shields.io/badge/5G-IOT Integration-steelblue?style=for-the-badge&logo=globe">
  <img src="https://img.shields.io/badge/Versión-1.0.0-brightgreen?style=for-the-badge">
</p>
# Nuclora5G Docker Lab — Núcleo 5G Normal vs. Integrado (5G-LoRaWAN)

Laboratorio contenerizado para desplegar y comparar de forma independiente un **núcleo 5G Standalone normal** (OpenAirInterface) y un **núcleo 5G integrado con Nuclora5G**, sin máquinas virtuales y con pruebas tanto en laboratorio (bróker MQTT local) como con dispositivos LoRaWAN reales (TTN).

---

## 1. Requisitos y versiones de Ubuntu válidas

- **Sistema operativo:** **Ubuntu 22.04 LTS (Jammy Jellyfish)** o **Ubuntu 24.04 LTS (Noble Numbat)** en arquitectura `x86_64` (64-bit).
- **Hardware recomendado:** CPU multicore (`x86_64`), mínimo 4 GB de RAM (8 GB recomendados para ejecutar ambos núcleos en paralelo) y 10 GB libres en disco.

---

## 2. Preparación del sistema anfitrión (Docker y red)

Instala las herramientas base, Docker Engine oficial con Docker Compose v2 (evitando la versión Snap) y activa el reenvío IP necesario para el núcleo 5G:

```bash
sudo apt update
sudo apt install -y git curl tmux python3-cryptography python3-paho-mqtt

# Instalar Docker Engine oficial + Docker Compose v2
curl -fsSL [https://get.docker.com](https://get.docker.com) | sudo sh
sudo usermod -aG docker "$USER"

# Activar IP forwarding (requerido por OAI CN5G)
echo "net.ipv4.conf.all.forwarding=1" | sudo tee /etc/sysctl.d/99-5gcore.conf
sudo sysctl --system
```

> Cierra sesión y vuelve a entrar para que el grupo `docker` se aplique de forma permanente. Comprueba la instalación con `docker compose version`.

---

## 3. Arquitectura de aislamiento (Normal vs. Integrado)

Ambos despliegues conviven sin interferirse gracias a proyectos Compose, prefijos de contenedor y subredes independientes dentro de `~/nuclora5g-docker-lab`:

| Parámetro | Núcleo 5G Normal | Núcleo 5G Integrado (Nuclora5G) |
| :--- | :--- | :--- |
| **Directorio** | `nuclora5g-docker-lab/5g-normal/` | `nuclora5g-docker-lab/5g-integrado/` |
| **Bróker MQTT local** | No aplica | `nuclora5g-docker-lab/5g-integrado/mosquitto/` |
| **Proyecto Compose (`.env`)** | `5g-normal` | `5g-integrado` |
| **Contenedores** | `oai-*`, `mysql` | `nuclora-*`, `nuclora-mosquitto` |
| **Red Docker bridge** | `demo-oai-public-net` | `nuclora-public-net` |
| **Subred IPv4** | `192.168.70.128/26` | `192.168.71.128/26` |

---

## 4. Despliegue rápido (usando las imágenes preconstruidas de este repositorio)

Al clonar este repositorio en `~/nuclora5g-docker-lab`, los contenedores de Nuclora5G ya incluyen los scripts, dependencias de Python, parches y bases de datos listos:

```bash
cd ~
git clone [https://github.com/teslardterra/nuclora5g-docker-lab.git](https://github.com/teslardterra/nuclora5g-docker-lab.git)

# 1. Levantar Núcleo 5G Normal
cd ~/nuclora5g-docker-lab/5g-normal
sudo docker compose -f docker-compose-basic-nrf.yaml up -d

# 2. Levantar Núcleo 5G Integrado
cd ~/nuclora5g-docker-lab/5g-integrado
sudo docker compose -f docker-compose-nuclora.yaml up -d

# 3. Levantar Mosquitto local
cd ~/nuclora5g-docker-lab/5g-integrado/mosquitto
sudo docker compose up -d

# 4. Arrancar los 8 procesos de Nuclora5G en tmux
cd ~/nuclora5g-docker-lab
sudo bash arrancar-nuclora.sh
```

*(Pulsa `Ctrl+B` y luego `d` para salir de `tmux` dejando los procesos en segundo plano).*

---

## 5. Guía rápida de `tmux`

Todos los atajos dentro de la sesión `nuclora` comienzan pulsando **`Ctrl+B`**, soltando ambas teclas, y pulsando después la tecla correspondiente:

| Acción | Atajo / Comando |
| :--- | :--- |
| Ir a una ventana (0=NRF ... 7=UPF-2) | `Ctrl+B` luego `0` a `7` |
| Ventana siguiente / anterior | `Ctrl+B` luego `n` / `p` |
| Lista interactiva de ventanas | `Ctrl+B` luego `w` |
| Scroll en los logs (`q` para salir) | `Ctrl+B` luego `[` |
| Salir dejando todo en segundo plano | `Ctrl+B` luego `d` |
| Volver a entrar a los logs | `sudo tmux attach -t nuclora` |
| Listar sesiones activas | `sudo tmux ls` |
| Detener los 8 procesos de golpe | `sudo tmux kill-session -t nuclora` |
| Reiniciar solo un componente | Ir a su pestaña → `Ctrl+C` → relanzar `python3 server_X.py` |

---

## 6. Cómo arrancar, parar y alternar cada núcleo

> **Nota:** Usa `stop` y `start` en lugar de `down` si quieres conservar el estado actual de las bases de datos SQLite dentro de los contenedores.

### Núcleo 5G Normal
```bash
# Arrancar
cd ~/nuclora5g-docker-lab/5g-normal
sudo docker compose -f docker-compose-basic-nrf.yaml start

# Parar
cd ~/nuclora5g-docker-lab/5g-normal
sudo docker compose -f docker-compose-basic-nrf.yaml stop
```

### Núcleo 5G Integrado + Mosquitto + Nuclora5G
```bash
# Arrancar todo el entorno integrado
cd ~/nuclora5g-docker-lab/5g-integrado
sudo docker compose -f docker-compose-nuclora.yaml start
cd ~/nuclora5g-docker-lab/5g-integrado/mosquitto
sudo docker compose start
cd ~/nuclora5g-docker-lab
sudo bash arrancar-nuclora.sh

# Parar todo el entorno integrado
sudo tmux kill-session -t nuclora 2>/dev/null
cd ~/nuclora5g-docker-lab/5g-integrado/mosquitto
sudo docker compose stop
cd ~/nuclora5g-docker-lab/5g-integrado
sudo docker compose -f docker-compose-nuclora.yaml stop
```

---

## 7. Suite de pruebas automatizadas (`suite_pruebas.py`)

Ejecuta el menú interactivo de pruebas desde la raíz del repositorio:

```bash
cd ~/nuclora5g-docker-lab
sudo python3 suite_pruebas.py
```

- **Opciones 1–9 (Batería funcional):** Verifica automáticamente (`PASS/FAIL`) autenticación exitosa, fallo de 1.er nivel (AMF/UDR), fallo de 2.º nivel (AUSF/HICC), datos con sesión abierta, rechazo sin sesión, pérdida de paquetes dentro de rango, descarte fuera de rango y cierre automático de sesión al llegar a `SessionDuration`.
- **Opción 10 (Estrés y latencia):** Envía lotes configurables de mensajes renovando sesiones automáticamente y mide latencias de autenticación, latencias de datos y tasa de mensajes/segundo.
- **Opción 11 (Comparativa Normal vs. Integrado):** Mide CPU%, RAM (MiB) y red mediante `docker stats` comparando los contenedores `oai-*` frente a `nuclora-*` (con y sin Mosquitto), guardando la comparativa en `comparativa_recursos.json`.

---

## 8. Comandos útiles de diagnóstico y operación

### Estado y recursos de los contenedores
```bash
# Ver estado y redes de todos los contenedores
sudo docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Networks}}"

# Consumo en tiempo real
sudo docker stats --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}"
```

### Consultar las 3 bases de datos SQLite de Nuclora5G
```bash
# Suscriptores registrados (UDR)
sudo docker exec nuclora-udr python3 -c 'import sqlite3; c=sqlite3.connect("/UDR/SubscribersLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), hex(PSK), SessionDuration, Registered_at FROM SuscribersLoRa").fetchall())'

# Sesiones activas (SMF)
sudo docker exec nuclora-smf python3 -c 'import sqlite3; c=sqlite3.connect("/SMF/SessionsLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), hex(SessionNonce), hex(DerivationNonce), SessionDuration, SessionCounter FROM SessionsLoRa").fetchall())'

# Transmisiones descifradas (UDR)
sudo docker exec nuclora-udr python3 -c 'import sqlite3; c=sqlite3.connect("/UDR/TransmissionsLoRa.db").cursor(); print(c.execute("SELECT id, hex(DeviceID), Received_at, Received_data, hex(Data_type) FROM TransmissionsLoRa").fetchall())'
```

### Diagnóstico de red interna, MQTT y logs OAI
```bash
# Comprobar resolución DNS interna hacia el NRF
sudo docker exec nuclora-smf python3 -c 'import socket; print("nuclora-nrf ->", socket.gethostbyname("nuclora-nrf"))'

# Escuchar en vivo el bróker Mosquitto local
sudo docker exec -it nuclora-mosquitto mosquitto_sub -h localhost -p 1883 -t "nuclora/pruebas" -v

# Publicar un mensaje manual al bróker local
sudo docker exec nuclora-mosquitto mosquitto_pub -h localhost -p 1883 -t "nuclora/pruebas" -m '{"uplink_message": {"frm_payload": "<BASE64>"}}'

# Ver logs nativos de OAI (ej. AMF y UPF)
sudo docker logs --tail 50 nuclora-amf
sudo docker logs --tail 50 nuclora-upf
```

---

## 9. Cómo probar con dispositivos LoRaWAN reales (TTN)

El mismo entorno integrado permite recibir tráfico real desde **The Things Network (TTN)** u otro servidor de red LoRaWAN:

### 9.1. Configurar el receptor MQTT del UPF
1. En la consola de TTN (**Integrations → MQTT**), obtén el servidor regional (ej. `eu1.cloud.thethings.network`), usuario (`<app-id>@ttn`), contraseña (*API key*) y tópico (`v3/<app-id>@ttn/devices/+/up`).
2. Edita `/UPF/mqtt_ttn_reciver_UPF.py` dentro del contenedor `nuclora-upf`:
   - Actualiza `BROKER_URL`, `BROKER_PORT` (`1883` o `8883` con TLS), `TOPIC`, `USERNAME` y `PASSWORD`.
   - Descomenta `mqtt_client.username_pw_set(USERNAME, PASSWORD)` en `main()`.
   - Si usas el puerto `8883`, añade `mqtt_client.tls_set()` antes de `mqtt_client.connect(...)`.
3. Reinicia la pestaña `UPF-2` en `tmux` (`Ctrl+C` y `python3 mqtt_ttn_reciver_UPF.py`).

### 9.2. Registrar el dispositivo real fuera de banda (*out of band*) en el UDR

```bash
sudo docker exec nuclora-udr python3 -c '
import sqlite3
conn = sqlite3.connect("/UDR/SubscribersLoRa.db")
conn.execute(
    "INSERT OR REPLACE INTO SuscribersLoRa (DeviceID, PSK, SessionDuration) VALUES (?, ?, ?)",
    (bytes.fromhex("AABBCC"), bytes.fromhex("0123456789abcdef0123456789abcdef"), 10)
)
conn.commit()
conn.close()
'
```

### 9.3. Formato del payload en el nodo IoT real
Tras la unión estándar LoRaWAN, los mensajes deben seguir el formato binario del protocolo Nuclora5G (máximo 51 bytes para compatibilidad con SF12):

- **Derivación de clave:** PBKDF2-HMAC-SHA1 (1000 iteraciones, 32 bytes) con entrada `DeviceID (3 B) + PSK (16 B) + DerivationNonce (1 B)` y *salt* `DerivationNonce (1 B)`.
- **Cifrado:** ChaCha20 con la clave derivada de 32 bytes y `DerivationNonce` extendido a 16 bytes (big-endian, ceros a la izquierda).
- **Mensaje de autenticación (9 bytes):** `0x00` (1 B, plano) + `DeviceID` (3 B, plano) + `DerivationNonce` (1 B, plano) + `ChaCha20(SessionNonce [1 B] + HICC [3 B])`, siendo `HICC` los 3 primeros bytes del MD5 de los 6 bytes previos sin cifrar.
- **Mensaje de datos (mínimo 5 bytes):** `PayloadType` (`0x01`–`0xFF`, 1 B, plano) + `DeviceID` (3 B, plano) + `ChaCha20(SessionNonce [1 B] + Data)`, incrementando `SessionNonce` en 1 en cada transmisión (módulo 256).

---

## 10. Referencia: cómo se construyó el entorno desde cero

Para replicar el entorno desde los repositorios originales (`oai-cn5g-fed` y `proyecto-nuclora5g`) sin usar las imágenes preconstruidas:

1. **Clonar OAI CN5G** en `5g-normal/` y fijar `COMPOSE_PROJECT_NAME=5g-normal` en `.env`.
2. **Duplicar en `5g-integrado/`**, fijar `COMPOSE_PROJECT_NAME=5g-integrado`, renombrar contenedores (`oai-*` → `nuclora-*`, `mysql` → `nuclora-mysql`) y aislar la red (`nuclora-public-net`, subred `192.168.71.128/26`).
3. **Levantar Mosquitto** en `5g-integrado/mosquitto/` (`eclipse-mosquitto:2`, puerto `1883`, `allow_anonymous true`) conectado a la red externa `nuclora-public-net`.
4. **Parchear e inyectar `despliegue-contenerizado`** de `proyecto-nuclora5g`:
   - Reemplazar `contenedor-` por `nuclora-` en todos los `*.py`.
   - Corregir la firma en `UDR/connection_handler_UDR.py`: `def handle_client(conn, addr, addresses):`.
   - Configurar `UPF/mqtt_ttn_reciver_UPF.py` apuntando a `nuclora-mosquitto:1883`, tópico `nuclora/pruebas` y comentando `username_pw_set`.
   - Copiar las 7 carpetas con `docker cp`, instalar `python3`, `python3-cryptography` (también en `AUSF`), `pycryptodome` (en `UDR`) y `python3-paho-mqtt` (en `UPF`), y ejecutar los 3 scripts `create_*_db.py`.
END_README
