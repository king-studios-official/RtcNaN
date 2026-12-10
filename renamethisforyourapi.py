import random
import time
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="RtcNaN Master Room-Code API")

# Allow Unity Editor / WebGL / REST tools to query cleanly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ROOM_TTL_SECONDS = 300  # Rooms auto-expire after 5 minutes
rooms = {}  # room_code -> dict


class RoomCreateRequest(BaseModel):
    roomCode: str
    hostPeerId: str
    hostIp: str = ""
    hostSdp: str


class RoomJoinRequest(BaseModel):
    clientPeerId: str
    clientIp: str = ""
    clientSdp: str


def cleanup_expired_rooms():
    now = time.time()
    expired = [code for code, r in rooms.items() if now > r["expiresAt"]]
    for code in expired:
        del rooms[code]


def random_uid() -> int:
    return random.randint(1, 4294967295)


# =====================================================================
# HEALTH & ROOT CHECKS
# =====================================================================

@app.get("/")
@app.head("/")
@app.get("/health")
@app.head("/health")
def health_check():
    return {"status": "online", "activeRooms": len(rooms)}


# =====================================================================
# UNITY EDITOR LOBBY INSPECTOR ROUTES (Must come BEFORE /rooms/{code})
# =====================================================================

@app.get("/rooms")
def list_all_rooms():
    cleanup_expired_rooms()
    now = time.time()
    return {
        "rooms": [
            {
                "roomCode": code,
                "hostPeerId": r["hostPeerId"],
                "hostIp": r["hostIp"],
                "playerCount": len(r["roster"]),
                "expiresInSeconds": max(0, int(r["expiresAt"] - now)),
            }
            for code, r in rooms.items()
        ]
    }


# =====================================================================
# ROOM LIFECYCLE & WEBRTC SIGNALING ROUTES
# =====================================================================

@app.post("/rooms/create")
@app.post("/rooms/migrate")
def create_or_migrate_room(req: RoomCreateRequest):
    cleanup_expired_rooms()
    code = req.roomCode.strip().upper()
    if not code or not req.hostPeerId or not req.hostSdp:
        raise HTTPException(status_code=400, detail="Missing required fields")

    assigned_uid = random_uid()
    roster = [{"peerId": req.hostPeerId, "serverUid": assigned_uid}]

    rooms[code] = {
        "roomCode": code,
        "hostPeerId": req.hostPeerId,
        "hostIp": req.hostIp,
        "hostSdp": req.hostSdp,
        "roster": roster,
        "pendingClients": [],
        "expiresAt": time.time() + ROOM_TTL_SECONDS,
    }

    return {
        "roomCode": code,
        "hostPeerId": req.hostPeerId,
        "assignedUid": assigned_uid,
        "hostIp": req.hostIp,
        "hostSdp": req.hostSdp,
        "roster": roster,
    }


@app.get("/rooms/{code}")
def get_room(code: str):
    cleanup_expired_rooms()
    room = rooms.get(code.strip().upper())
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    assigned_uid = random_uid()
    return {
        "roomCode": room["roomCode"],
        "hostPeerId": room["hostPeerId"],
        "assignedUid": assigned_uid,
        "hostIp": room["hostIp"],
        "hostSdp": room["hostSdp"],
        "roster": room["roster"],
    }


@app.post("/rooms/{code}/join")
def join_room(code: str, req: RoomJoinRequest):
    cleanup_expired_rooms()
    room = rooms.get(code.strip().upper())
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    client_uid = random_uid()
    room["roster"].append({"peerId": req.clientPeerId, "serverUid": client_uid})
    room["pendingClients"].append({
        "clientPeerId": req.clientPeerId,
        "clientUid": client_uid,
        "clientIp": req.clientIp,
        "clientSdp": req.clientSdp,
    })
    room["expiresAt"] = time.time() + ROOM_TTL_SECONDS

    return {"ok": True, "assignedUid": client_uid}


@app.get("/rooms/{code}/poll")
def poll_room(code: str):
    cleanup_expired_rooms()
    room = rooms.get(code.strip().upper())
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    pending = list(room["pendingClients"])
    room["pendingClients"].clear()
    room["expiresAt"] = time.time() + ROOM_TTL_SECONDS

    return {"pendingClients": pending}


@app.delete("/rooms/{code}")
def delete_room(code: str):
    key = code.strip().upper()
    if key in rooms:
        del rooms[key]
        return {"deleted": key}
    raise HTTPException(status_code=404, detail="Room not found")
