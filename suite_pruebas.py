#!/usr/bin/env python3
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import paho.mqtt.publish as publish
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

# --- Configuración del entorno ---
BROKER = "127.0.0.1"
PORT = 1883
TOPIC = "nuclora/pruebas"

DEVICE_ID_OK = bytes.fromhex("010203")
DEVICE_ID_UNREG = bytes.fromhex("999999")
PSK_OK = bytes.fromhex("00112233445566778899aabbccddeeff")
PSK_BAD = bytes.fromhex("ffffffffffffffffffffffffffffffff")
SESSION_DURATION = 5

BENCH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "comparativa_recursos.json")


def detectar_docker():
    r = subprocess.run(["docker", "ps"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return ["docker"] if r.returncode == 0 else ["sudo", "docker"]


DOCKER = detectar_docker()


# --- Utilidades Docker y BD ---
def run_cmd(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def py_en_contenedor(contenedor, codigo):
    rc, out, err = run_cmd(DOCKER + ["exec", contenedor, "python3", "-c", codigo])
    if rc != 0:
        raise RuntimeError(f"Error en {contenedor}: {err}")
    return out


def asegurar_suscriptor():
    code = f"""
import sqlite3
conn = sqlite3.connect("/UDR/SubscribersLoRa.db")
cur = conn.cursor()
cur.execute(
    "INSERT OR REPLACE INTO SuscribersLoRa (DeviceID, PSK, SessionDuration) VALUES (?, ?, ?)",
    (bytes.fromhex("{DEVICE_ID_OK.hex()}"), bytes.fromhex("{PSK_OK.hex()}"), {SESSION_DURATION})
)
conn.commit()
conn.close()
"""
    py_en_contenedor("nuclora-udr", code)


def limpiar_sesiones_y_transmisiones():
    py_en_contenedor(
        "nuclora-smf",
        'import sqlite3; c=sqlite3.connect("/SMF/SessionsLoRa.db"); c.execute("DELETE FROM SessionsLoRa"); c.commit(); c.close()',
    )
    py_en_contenedor(
        "nuclora-udr",
        'import sqlite3; c=sqlite3.connect("/UDR/TransmissionsLoRa.db"); c.execute("DELETE FROM TransmissionsLoRa"); c.commit(); c.close()',
    )


def obtener_sesiones():
    code = """
import sqlite3, json
c = sqlite3.connect("/SMF/SessionsLoRa.db").cursor()
rows = c.execute("SELECT id, hex(DeviceID), hex(SessionNonce), hex(DerivationNonce), SessionDuration, SessionCounter FROM SessionsLoRa").fetchall()
print(json.dumps(rows))
"""
    return json.loads(py_en_contenedor("nuclora-smf", code))


def obtener_transmisiones():
    code = """
import sqlite3, json
c = sqlite3.connect("/UDR/TransmissionsLoRa.db").cursor()
rows = c.execute("SELECT id, hex(DeviceID), Received_at, hex(Received_data), hex(Data_type) FROM TransmissionsLoRa ORDER BY id ASC").fetchall()
print(json.dumps(rows))
"""
    return json.loads(py_en_contenedor("nuclora-udr", code))


def obtener_suscriptores():
    code = """
import sqlite3, json
c = sqlite3.connect("/UDR/SubscribersLoRa.db").cursor()
rows = c.execute("SELECT id, hex(DeviceID), hex(PSK), SessionDuration FROM SuscribersLoRa").fetchall()
print(json.dumps(rows))
"""
    return json.loads(py_en_contenedor("nuclora-udr", code))


# --- Criptografía y envío MQTT del protocolo Nuclora5G ---
def derive_key(device_id: bytes, psk: bytes, deriv_nonce: bytes) -> bytes:
    combinacion = device_id + psk + deriv_nonce
    return hashlib.pbkdf2_hmac("sha1", combinacion, deriv_nonce, 1000, dklen=32)


def chacha20_encrypt(data: bytes, key: bytes, nonce_int: int) -> bytes:
    nonce = nonce_int.to_bytes(16, "big")
    cipher = Cipher(algorithms.ChaCha20(key, nonce), mode=None, backend=default_backend())
    return cipher.encryptor().update(data)


def construir_auth(device_id: bytes, psk: bytes, deriv_int: int, sess_int: int, corromper_hicc=False) -> bytes:
    deriv_b = bytes([deriv_int])
    sess_b = bytes([sess_int])
    key = derive_key(device_id, psk, deriv_b)
    cabecera = b"\x00" + device_id + deriv_b
    hicc = hashlib.md5(cabecera + sess_b).digest()[:3]
    if corromper_hicc:
        hicc = bytes([hicc[0] ^ 0xFF, hicc[1], hicc[2]])
    return cabecera + chacha20_encrypt(sess_b + hicc, key, deriv_int)


def construir_datos(device_id: bytes, psk: bytes, deriv_int: int, sess_int: int, texto: bytes, payload_type=1) -> bytes:
    deriv_b = bytes([deriv_int])
    key = derive_key(device_id, psk, deriv_b)
    enc = chacha20_encrypt(bytes([sess_int % 256]) + texto, key, deriv_int)
    return bytes([payload_type]) + device_id + enc


def enviar_mqtt(payload: bytes, etiqueta=""):
    msg = json.dumps({"uplink_message": {"frm_payload": base64.b64encode(payload).decode()}})
    publish.single(TOPIC, payload=msg, hostname=BROKER, port=PORT)
    if etiqueta:
        print(f"  -> [MQTT] {etiqueta} ({len(payload)} B) hex={payload.hex()}")


def esperar_condicion(fn, timeout=4.0, paso=0.15):
    inicio = time.perf_counter()
    while time.perf_counter() - inicio < timeout:
        res = fn()
        if res:
            return True, (time.perf_counter() - inicio) * 1000.0
        time.sleep(paso)
    return False, (time.perf_counter() - inicio) * 1000.0


def veredicto(nombre, ok, detalle):
    estado = "PASS" if ok else "FAIL"
    print(f"[{estado}] {nombre} -> {detalle}\n")
    return ok


# --- BLOQUE A: Casos del protocolo ---
def test_1_auth_ok(deriv=0x2A, sess=0x10):
    print("\n--- Test 1: Autenticación exitosa (FL + SL) ---")
    asegurar_suscriptor()
    limpiar_sesiones_y_transmisiones()
    enviar_mqtt(construir_auth(DEVICE_ID_OK, PSK_OK, deriv, sess), "AUTH válida")
    ok, ms = esperar_condicion(lambda: len(obtener_sesiones()) == 1)
    ses = obtener_sesiones()
    return veredicto("Auth exitosa", ok, f"Sesiones en SMF={ses} ({ms:.0f} ms)")


def test_2_auth_fallo_fl():
    print("\n--- Test 2: Fallo 1er nivel de autenticación (DeviceID no registrado) ---")
    limpiar_sesiones_y_transmisiones()
    enviar_mqtt(construir_auth(DEVICE_ID_UNREG, PSK_OK, 0x2B, 0x10), "AUTH DeviceID 999999")
    time.sleep(1.5)
    ses = obtener_sesiones()
    return veredicto("Fallo 1er nivel (AMF/UDR)", len(ses) == 0, f"Sesiones en SMF={ses} (esperado: [])")


def test_3_auth_fallo_sl():
    print("\n--- Test 3: Fallo 2º nivel de autenticación (PSK/HICC inválido) ---")
    asegurar_suscriptor()
    limpiar_sesiones_y_transmisiones()
    enviar_mqtt(construir_auth(DEVICE_ID_OK, PSK_BAD, 0x2C, 0x10), "AUTH PSK errónea")
    time.sleep(1.5)
    ses = obtener_sesiones()
    return veredicto("Fallo 2º nivel (AUSF)", len(ses) == 0, f"Sesiones en SMF={ses} (esperado: [])")


def test_4_datos_ok():
    print("\n--- Test 4: Datos con sesión abierta y SessionNonce coincidente ---")
    if not test_1_auth_ok(0x2A, 0x10):
        return veredicto("Datos con sesión", False, "Falló la autenticación previa")
    enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, 0x10, b"Temp:23.5C"), "DATOS nonce=0x10")
    ok, ms = esperar_condicion(lambda: len(obtener_transmisiones()) == 1)
    tx = obtener_transmisiones()
    recibido = bytes.fromhex(tx[0][3]).decode(errors="ignore") if tx else ""
    return veredicto("Datos válidos", ok and recibido == "Temp:23.5C", f"UDR='{recibido}' ({ms:.0f} ms)")


def test_5_datos_sin_sesion():
    print("\n--- Test 5: Datos SIN sesión abierta ---")
    asegurar_suscriptor()
    limpiar_sesiones_y_transmisiones()
    enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, 0x10, b"SIN_SESION"), "DATOS sin auth previa")
    time.sleep(1.5)
    tx = obtener_transmisiones()
    return veredicto("Datos sin sesión", len(tx) == 0, f"Transmisiones en UDR={len(tx)} (esperado: 0)")


def test_6_perdida_paquetes_en_rango():
    print("\n--- Test 6: Pérdida de paquetes (SessionNonce adelantado DENTRO de rango) ---")
    if not test_1_auth_ok(0x2A, 0x10):
        return veredicto("Pérdida en rango", False, "Falló la autenticación previa")
    # Esperado: 0x10. Saltamos 0x10 y 0x11 (2 perdidos) y enviamos 0x12 (dentro de [0x10, 0x15])
    enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, 0x12, b"SALTO_2_PKTS"), "DATOS nonce=0x12 (2 perdidos)")
    ok, ms = esperar_condicion(lambda: len(obtener_transmisiones()) == 1)
    tx = obtener_transmisiones()
    ses = obtener_sesiones()
    recibido = bytes.fromhex(tx[0][3]).decode(errors="ignore") if tx else ""
    contador = ses[0][5] if ses else None
    return veredicto(
        "Recuperación pérdida de paquetes",
        ok and recibido == "SALTO_2_PKTS" and contador == 3,
        f"UDR='{recibido}', SessionCounter={contador} (esperado: 3) ({ms:.0f} ms)",
    )


def test_7_nonce_fuera_de_rango():
    print("\n--- Test 7: SessionNonce NO coincidente y FUERA de rango ---")
    if not test_1_auth_ok(0x2A, 0x10):
        return veredicto("Nonce fuera de rango", False, "Falló la autenticación previa")
    # Rango válido: [0x10, 0x15]. Enviamos 0x50 -> debe descartarse y mantener la sesión intacta
    enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, 0x50, b"FUERA_RANGO"), "DATOS nonce=0x50 (fuera de rango)")
    time.sleep(1.5)
    tx = obtener_transmisiones()
    ses = obtener_sesiones()
    ok = len(tx) == 0 and len(ses) == 1 and ses[0][5] == 0
    return veredicto(
        "Descarte fuera de rango",
        ok,
        f"UDR={len(tx)} (esp: 0), Sesión intacta={len(ses)==1}, Counter={ses[0][5] if ses else None} (esp: 0)",
    )


def test_8_cierre_automatico_sesion():
    print(f"\n--- Test 8: Cierre automático de sesión al alcanzar SessionDuration ({SESSION_DURATION}) ---")
    if not test_1_auth_ok(0x2A, 0x10):
        return veredicto("Cierre de sesión", False, "Falló la autenticación previa")

    for i in range(SESSION_DURATION):
        nonce = (0x10 + i) % 256
        payload = f"MSG_{i+1}".encode()
        enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, nonce, payload), f"DATOS #{i+1}/{SESSION_DURATION} nonce=0x{nonce:02x}")
        esperar_condicion(lambda n=i + 1: len(obtener_transmisiones()) >= n, timeout=3.0)

    # Comprobar que la sesión se eliminó en SMF
    cerrada, _ = esperar_condicion(lambda: len(obtener_sesiones()) == 0, timeout=2.0)

    # Enviar un 6º mensaje: debe descartarse porque la sesión ya está cerrada
    enviar_mqtt(construir_datos(DEVICE_ID_OK, PSK_OK, 0x2A, 0x10 + SESSION_DURATION, b"MSG_EXTRA"), "DATOS #6 (debe descartarse)")
    time.sleep(1.2)
    total_tx = len(obtener_transmisiones())
    ok = cerrada and total_tx == SESSION_DURATION
    return veredicto(
        "Cierre automático de sesión",
        ok,
        f"Sesión cerrada={cerrada}, Mensajes guardados={total_tx}/{SESSION_DURATION} (el #6 fue descartado)",
    )


def ejecutar_toda_bateria():
    resultados = [
        test_1_auth_ok(),
        test_2_auth_fallo_fl(),
        test_3_auth_fallo_sl(),
        test_4_datos_ok(),
        test_5_datos_sin_sesion(),
        test_6_perdida_paquetes_en_rango(),
        test_7_nonce_fuera_de_rango(),
        test_8_cierre_automatico_sesion(),
    ]
    print("=" * 60)
    print(f"RESUMEN BATERÍA FUNCIONAL: {sum(resultados)}/{len(resultados)} PASS")
    print("=" * 60)


# --- BLOQUE B: Rendimiento y comparativa de recursos ---
def a_mib(valor_str):
    m = re.match(r"([\d.]+)\s*([KMGT]?i?B)", valor_str.strip(), re.I)
    if not m:
        return 0.0
    num, unit = float(m.group(1)), m.group(2).lower()
    factores = {
        "b": 1 / (1024 * 1024),
        "kb": 1 / 1000,
        "kib": 1 / 1024,
        "mb": 1000 / 1024,
        "mib": 1.0,
        "gb": 1000 * 1000 / 1024,
        "gib": 1024.0,
    }
    return num * factores.get(unit, 1.0)


def medir_stats_docker():
    rc, out, err = run_cmd(
        DOCKER + ["stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.NetIO}}"]
    )
    if rc != 0:
        print(f"Error ejecutando docker stats: {err}")
        return {}, {}

    normal = {}
    integrado = {}
    for linea in out.splitlines():
        partes = linea.split("|")
        if len(partes) != 4:
            continue
        name, cpu_s, mem_s, net_s = partes
        cpu = float(cpu_s.replace("%", "").strip() or 0.0)
        mem_used = a_mib(mem_s.split("/")[0])
        entry = {"cpu": cpu, "mem_mib": round(mem_used, 2), "net": net_s.strip()}
        if name.startswith("nuclora-"):
            integrado[name] = entry
        elif name.startswith("oai-") or name == "mysql":
            normal[name] = entry
    return normal, integrado


def imprimir_resumen_grupo(titulo, grupo):
    if not grupo:
        print(f"\n[{titulo}] No hay contenedores activos.")
        return None
    total_cpu = sum(v["cpu"] for v in grupo.values())
    total_mem = sum(v["mem_mib"] for v in grupo.values())
    print(f"\n=== {titulo} ({len(grupo)} contenedores) ===")
    print(f"{'Contenedor':<22} {'CPU %':>8} {'RAM (MiB)':>11}   {'Red (RX / TX)'}")
    print("-" * 68)
    for k in sorted(grupo):
        v = grupo[k]
        print(f"{k:<22} {v['cpu']:>7.2f}% {v['mem_mib']:>10.2f}   {v['net']}")
    print("-" * 68)
    print(f"{'TOTAL':<22} {total_cpu:>7.2f}% {total_mem:>10.2f}")
    return {"contenedores": len(grupo), "cpu_total": round(total_cpu, 2), "mem_mib_total": round(total_mem, 2), "detalle": grupo}


def test_10_estres_latencia():
    print("\n--- Test 10: Rendimiento y latencia extremo a extremo en Nuclora5G ---")
    try:
        n_msgs = int(input("¿Cuántos mensajes de datos enviar? [20]: ").strip() or "20")
    except ValueError:
        n_msgs = 20

    asegurar_suscriptor()
    limpiar_sesiones_y_transmisiones()

    lat_auth = []
    lat_data = []
    enviados = 0
    deriv = 0x30

    t_global = time.perf_counter()
    while enviados < n_msgs:
        # Abrir sesión nueva cada SESSION_DURATION mensajes
        deriv = (deriv + 1) % 256
        sess_base = 0x10
        enviar_mqtt(construir_auth(DEVICE_ID_OK, PSK_OK, deriv, sess_base))
        ok_a, ms_a = esperar_condicion(lambda: len(obtener_sesiones()) == 1, timeout=4.0, paso=0.05)
        if not ok_a:
            print("Error: no se abrió la sesión durante la prueba de estrés.")
            return
        lat_auth.append(ms_a)

        lote = min(SESSION_DURATION, n_msgs - enviados)
        for j in range(lote):
            esperado_tx = enviados + 1
            enviar_mqtt(
                construir_datos(DEVICE_ID_OK, PSK_OK, deriv, (sess_base + j) % 256, f"PERF_{esperado_tx}".encode())
            )
            ok_d, ms_d = esperar_condicion(lambda x=esperado_tx: len(obtener_transmisiones()) >= x, timeout=4.0, paso=0.05)
            if ok_d:
                lat_data.append(ms_d)
            enviados += 1
        # Esperar cierre de sesión tras el 5º mensaje si quedan más por enviar
        if enviados < n_msgs:
            esperar_condicion(lambda: len(obtener_sesiones()) == 0, timeout=2.0, paso=0.05)

    duracion = time.perf_counter() - t_global
    _, stats_int = medir_stats_docker()

    print("\n--- Resultados de rendimiento Nuclora5G ---")
    print(f"Mensajes procesados   : {len(lat_data)}/{n_msgs} en {duracion:.2f} s ({len(lat_data)/duracion:.2f} msg/s)")
    if lat_auth:
        print(f"Latencia AUTH (ms)    : media={sum(lat_auth)/len(lat_auth):.1f} | min={min(lat_auth):.1f} | max={max(lat_auth):.1f}")
    if lat_data:
        print(f"Latencia DATOS (ms)   : media={sum(lat_data)/len(lat_data):.1f} | min={min(lat_data):.1f} | max={max(lat_data):.1f}")
    imprimir_resumen_grupo("Núcleo Integrado (tras carga)", stats_int)


def test_11_comparativa_recursos():
    print("\n--- Test 11: Comparativa de recursos (5G Normal vs 5G Integrado) ---")
    print("Midendo contenedores activos con docker stats...")
    normal, integrado = medir_stats_docker()

    guardado = {}
    if os.path.exists(BENCH_FILE):
        with open(BENCH_FILE, "r") as f:
            guardado = json.load(f)

    res_n = imprimir_resumen_grupo("Núcleo 5G NORMAL (oai-*)", normal)
    res_i = imprimir_resumen_grupo("Núcleo 5G INTEGRADO (nuclora-*)", integrado)

    if res_n:
        guardado["normal"] = res_n
    if res_i:
        # Guardar también el integrado excluyendo mosquitto para comparación justa 1:1 con OAI
        sin_mosq = {k: v for k, v in integrado.items() if k != "nuclora-mosquitto"}
        res_i["cpu_sin_mosquitto"] = round(sum(v["cpu"] for v in sin_mosq.values()), 2)
        res_i["mem_sin_mosquitto"] = round(sum(v["mem_mib"] for v in sin_mosq.values()), 2)
        guardado["integrado"] = res_i

    with open(BENCH_FILE, "w") as f:
        json.dump(guardado, f, indent=2)

    if "normal" in guardado and "integrado" in guardado:
        n = guardado["normal"]
        i = guardado["integrado"]
        diff_mem_total = i["mem_mib_total"] - n["mem_mib_total"]
        diff_mem_core = i.get("mem_sin_mosquitto", i["mem_mib_total"]) - n["mem_mib_total"]
        diff_cpu = i.get("cpu_sin_mosquitto", i["cpu_total"]) - n["cpu_total"]

        print("\n=== TABLA COMPARATIVA (guardada en comparativa_recursos.json) ===")
        print(f"{'Entorno':<34} {'CPU %':>8} {'RAM (MiB)':>11}")
        print("-" * 56)
        print(f"{'5G Normal (OAI)':<34} {n['cpu_total']:>7.2f}% {n['mem_mib_total']:>10.2f}")
        print(f"{'5G Integrado (solo NFs OAI+Py)':<34} {i.get('cpu_sin_mosquitto', i['cpu_total']):>7.2f}% {i.get('mem_sin_mosquitto', i['mem_mib_total']):>10.2f}")
        print(f"{'5G Integrado (+ Mosquitto)':<34} {i['cpu_total']:>7.2f}% {i['mem_mib_total']:>10.2f}")
        print("-" * 56)
        print(f"Overhead NFs Nuclora5G : CPU {diff_cpu:+.2f}% | RAM {diff_mem_core:+.2f} MiB")
        print(f"Overhead con Mosquitto : RAM {diff_mem_total:+.2f} MiB")
    else:
        falta = "NORMAL (~/5g-normal)" if "normal" not in guardado else "INTEGRADO (~/5g-integrado)"
        print(f"\nMedición guardada. Arranca el núcleo {falta} y vuelve a ejecutar la opción 11 para ver la tabla comparativa.")


def ver_estado_bds():
    print("\n--- Estado actual de las bases de datos ---")
    print("Suscriptores (UDR) :", obtener_suscriptores())
    print("Sesiones (SMF)     :", obtener_sesiones())
    txs = obtener_transmisiones()
    print(f"Transmisiones (UDR): {len(txs)} registros")
    for r in txs[-10:]:
        texto = bytes.fromhex(r[3]).decode(errors="replace")
        print(f"   id={r[0]} dev={r[1]} fecha={r[2]} tipo={r[4]} dato='{texto}'")


def menu():
    while True:
        print("""
================ SUITE DE PRUEBAS NUCLORA5G ================
[A] Casos del protocolo (validación automática PASS/FAIL)
  1. Autenticación exitosa (abre sesión en SMF)
  2. Fallo 1er nivel de autenticación (DeviceID no registrado)
  3. Fallo 2º nivel de autenticación (PSK/HICC inválido)
  4. Mensaje de datos con sesión abierta y nonce coincidente
  5. Mensaje de datos SIN sesión abierta (descartado)
  6. Pérdida de paquetes: nonce adelantado DENTRO de rango
  7. Nonce NO coincidente y FUERA de rango (descartado)
  8. Cierre automático de sesión al llegar al 5º mensaje
  9. Ejecutar TODA la batería funcional (1 a 8)

[B] Rendimiento y comparativa (Integrado vs Normal)
 10. Prueba de estrés y latencia en Nuclora5G
 11. Comparativa de CPU/RAM: Núcleo 5G Normal vs Integrado

[C] Utilidades
 12. Ver estado actual de las BDs (UDR y SMF)
 13. Limpiar BDs de sesiones y transmisiones
  0. Salir
============================================================""")
        op = input("Escoge una opción: ").strip()
        try:
            if op == "1": test_1_auth_ok()
            elif op == "2": test_2_auth_fallo_fl()
            elif op == "3": test_3_auth_fallo_sl()
            elif op == "4": test_4_datos_ok()
            elif op == "5": test_5_datos_sin_sesion()
            elif op == "6": test_6_perdida_paquetes_en_rango()
            elif op == "7": test_7_nonce_fuera_de_rango()
            elif op == "8": test_8_cierre_automatico_sesion()
            elif op == "9": ejecutar_toda_bateria()
            elif op == "10": test_10_estres_latencia()
            elif op == "11": test_11_comparativa_recursos()
            elif op == "12": ver_estado_bds()
            elif op == "13":
                limpiar_sesiones_y_transmisiones()
                print("BDs de sesiones y transmisiones vaciadas.")
            elif op == "0":
                break
            else:
                print("Opción no válida.")
        except Exception as e:
            print(f"[ERROR] {e}")


if __name__ == "__main__":
    menu()
