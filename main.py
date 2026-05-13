import httpx
import asyncio
import json
import base64
import uuid
import random
import string
from typing import Tuple
from google.protobuf import json_format, message as proto_message
from Crypto.Cipher import AES
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ff_proto import freefire_pb2, register_req_pb2

# ── Constantes ──────────────────────────────────────────────────────────────
MAIN_KEY = base64.b64decode('WWcmdGMlREV1aDYlWmNeOA==')
MAIN_IV  = base64.b64decode('Nm95WkRyMjJFM3ljaGpNJQ==')
RELEASEVERSION = "OB50"
USERAGENT = "Dalvik/2.1.0 (Linux; U; Android 13; CPH2095 Build/RKQ1.211119.001)"

CLIENT_ID     = "100067"
CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

REGION_URLS = {
    "IND": "https://client.ind.freefiremobile.com",
    "BR":  "https://client.us.freefiremobile.com",
    "US":  "https://client.us.freefiremobile.com",
    "NA":  "https://client.us.freefiremobile.com",
    "SAC": "https://client.us.freefiremobile.com",
}
DEFAULT_CLIENT_URL = "https://clientbp.ggpolarbear.com"

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Helpers criptografia ─────────────────────────────────────────────────────
def pad(text: bytes) -> bytes:
    n = AES.block_size - (len(text) % AES.block_size)
    return text + bytes([n] * n)

def aes_cbc_encrypt(key, iv, plaintext: bytes) -> bytes:
    return AES.new(key, AES.MODE_CBC, iv).encrypt(pad(plaintext))

async def json_to_proto(data: dict, msg) -> bytes:
    json_format.ParseDict(data, msg)
    return msg.SerializeToString()

def decode_proto(raw: bytes, msg_type):
    m = msg_type()
    m.ParseFromString(raw)
    return m

# ── Passo 1: Criar conta Guest na Garena ────────────────────────────────────
async def guest_register() -> dict:
    """
    Chama https://100067.connect.garena.com/api/v2/oauth/guest:register
    Retorna: { uid, password, ... }
    """
    url = f"https://{CLIENT_ID}.connect.garena.com/api/v2/oauth/guest:register"
    headers = {
        "User-Agent": USERAGENT,
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    payload = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "response_type": "token",
        "client_type": "2",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, data=payload, headers=headers)
        return r.json()

# ── Passo 2: Obter Access Token ──────────────────────────────────────────────
async def get_access_token(uid: str, password: str) -> Tuple[str, str]:
    url = "https://ffmconnect.live.gop.garenanow.com/oauth/guest/token/grant"
    payload = (
        f"uid={uid}&password={password}&response_type=token"
        f"&client_type=2&client_secret={CLIENT_SECRET}&client_id={CLIENT_ID}"
    )
    headers = {
        "User-Agent": USERAGENT,
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, data=payload, headers=headers)
        data = r.json()
        return data.get("access_token", "0"), data.get("open_id", "0")

# ── Passo 3: Major Login → JWT ───────────────────────────────────────────────
async def major_login(access_token: str, open_id: str) -> Tuple[str, str, str]:
    login_data = {
        "open_id": open_id,
        "open_id_type": "4",
        "login_token": access_token,
        "orign_platform_type": "4",
    }
    proto_bytes = await json_to_proto(login_data, freefire_pb2.LoginReq())
    encrypted   = aes_cbc_encrypt(MAIN_KEY, MAIN_IV, proto_bytes)

    headers = {
        "User-Agent": USERAGENT,
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/octet-stream",
        "Expect": "100-continue",
        "X-Unity-Version": "2018.4.11f1",
        "X-GA": "v1 1",
        "ReleaseVersion": RELEASEVERSION,
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            "https://loginbp.ggpolarbear.com/MajorLogin",
            content=encrypted,
            headers=headers,
        )
        res = json.loads(
            json_format.MessageToJson(decode_proto(r.content, freefire_pb2.LoginRes))
        )
    token      = res.get("token", "0")
    region     = res.get("lockRegion", "0")
    server_url = res.get("serverUrl", "0")
    return token, region, server_url

# ── Passo 4: Major Register → criar personagem ──────────────────────────────
async def major_register(access_token: str, open_id: str, region: str) -> dict:
    nickname = "Guest_" + "".join(random.choices(string.ascii_letters + string.digits, k=8))
    reg_data = {
        "nickname": nickname,
        "access_token": access_token,
        "open_id": open_id,
        "avatar_id": 102,
        "platform_type": 4,
        "platform_sdk_id": 4,
        "using_version": 1,
        "language": "en",
        "unknown_16": 0,
        "unknown_17": 0,
    }
    proto_bytes = await json_to_proto(reg_data, register_req_pb2.PlatformRegisterReq())
    encrypted   = aes_cbc_encrypt(MAIN_KEY, MAIN_IV, proto_bytes)

    client_url = REGION_URLS.get(region, DEFAULT_CLIENT_URL)

    headers = {
        "User-Agent": USERAGENT,
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/octet-stream",
        "Expect": "100-continue",
        "X-Unity-Version": "2018.4.11f1",
        "X-GA": "v1 1",
        "ReleaseVersion": RELEASEVERSION,
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            f"{client_url}/MajorRegister",
            content=encrypted,
            headers=headers,
        )
        return {"status": r.status_code, "raw_hex": r.content.hex(), "nickname": nickname}

# ── Fluxo Completo ───────────────────────────────────────────────────────────
async def create_guest_account(region: str = "BR") -> dict:
    # 1. Registrar guest na Garena
    guest_data = await guest_register()
    uid      = str(guest_data.get("uid", ""))
    password = str(guest_data.get("password", ""))

    if not uid or uid == "None":
        return {"success": False, "error": "Guest register falhou", "raw": guest_data}

    # 2. Obter access token
    access_token, open_id = await get_access_token(uid, password)
    if access_token == "0":
        return {"success": False, "error": "Token grant falhou", "uid": uid}

    # 3. Major Login → JWT
    token, lock_region, server_url = await major_login(access_token, open_id)

    # Usar região retornada pelo login se disponível
    if lock_region and lock_region != "0":
        region = lock_region

    return {
        "success": True,
        "uid": uid,
        "password": password,
        "open_id": open_id,
        "access_token": access_token,
        "jwt": token,
        "region": region,
        "server_url": server_url,
    }

# ── Endpoints da API ─────────────────────────────────────────────────────────
class GenerateRequest(BaseModel):
    quantity: int = 1
    region: str = "BR"

@app.get("/")
def root():
    return {"status": "online", "message": "Free Fire Guest Generator API"}

@app.post("/generate")
async def generate_accounts(req: GenerateRequest):
    quantity = min(req.quantity, 10)  # máximo 10 por vez
    tasks    = [create_guest_account(req.region) for _ in range(quantity)]
    results  = await asyncio.gather(*tasks, return_exceptions=True)
    accounts = []
    for r in results:
        if isinstance(r, Exception):
            accounts.append({"success": False, "error": str(r)})
        else:
            accounts.append(r)
    return {"accounts": accounts, "total": len(accounts)}

@app.post("/login")
async def login_existing(uid: str, password: str):
    access_token, open_id = await get_access_token(uid, password)
    if access_token == "0":
        return {"success": False, "error": "Credenciais inválidas"}
    token, region, server_url = await major_login(access_token, open_id)
    return {
        "success": True,
        "jwt": token,
        "region": region,
        "server_url": server_url,
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)