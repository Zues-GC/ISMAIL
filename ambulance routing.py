import sqlite3
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash

import sys
import traceback

# Prints immediately, before the slow library imports.
print("Starting Smart Ambulance Routing System...", flush=True)

try:
    import os
    import json
    import threading
    import subprocess
    import webbrowser
    from flask import Flask, request, jsonify, Response, session, redirect, url_for, render_template_string
    import osmnx as ox
    import networkx as nx

except Exception:
    traceback.print_exc()
    print(
        "\nA required library is missing. Install everything with:\n"
        "    pip install flask osmnx networkx scikit-learn\n",
        flush=True
    )
    input("Press Enter to close...")
    sys.exit(1)

app = Flask(__name__)
app.secret_key = os.environ.get('AMBULANCE_SECRET_KEY', 'change-this-local-development-secret-key')

# ---------------- SETTINGS ----------------

CENTER_POINT = (9.5624, 44.0770)      # (lat, lon) of Hargeisa
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GRAPH_FILE = os.path.join(BASE_DIR, "hargeisa.graphml")   # where a new copy is saved if none is found
GRAPH_DIST = 8000                     # metres around the center (only used for the one-time download)
PORT = 5000

# Hospital coordinates are embedded here; no JSON file or download is needed.
# Taken from the published Woqooyi Galbeed health-facility dataset where a
# Hargeysa location was available. Not guaranteed to list every hospital.
HOSPITALS = [
    {"name": "Edna Adan University Hospital", "lat": 9.5513, "lon": 44.0669},
    {"name": "Adna Adan Maternity Hospital", "lat": 9.5516, "lon": 44.0667},
    {"name": "Birjeex Military Hospital", "lat": 9.5510, "lon": 44.0554},
    {"name": "Disabled People Hospital", "lat": 9.5602, "lon": 44.0552},
    {"name": "Gargaar Multispecialty Hospital", "lat": 9.5600, "lon": 44.0618},
    {"name": "Hargeisa Hospital", "lat": 9.5619, "lon": 44.0557},
    {"name": "International Hospital", "lat": 9.5290, "lon": 44.0748},
    {"name": "Kaah Medical Centre", "lat": 9.5647, "lon": 44.0598},
    {"name": "Naaso Hablood Hospital", "lat": 9.5771, "lon": 44.1240},
]


# ---------------- SQLITE DATABASE ----------------

DATABASE_FILE = os.path.join(BASE_DIR, "ambulance_system.db")


def get_db():
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_database():
    """Create the database tables and copy the built-in hospitals into SQLite."""
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS Users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user'
                    CHECK (role IN ('admin', 'user')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS Hospitals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                lat REAL NOT NULL,
                lon REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS Routes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                hospital_name TEXT NOT NULL,
                start_lat REAL NOT NULL,
                start_lon REAL NOT NULL,
                distance_km REAL NOT NULL,
                estimated_minutes REAL NOT NULL,
                route_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES Users(id)
            );

            CREATE TABLE IF NOT EXISTS Search_History (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                searched_location TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES Users(id)
            );
        """)

        for hospital in HOSPITALS:
            db.execute(
                """INSERT INTO Hospitals (name, lat, lon)
                   VALUES (?, ?, ?)
                   ON CONFLICT(name) DO UPDATE SET
                       lat = excluded.lat, lon = excluded.lon""",
                (hospital["name"], hospital["lat"], hospital["lon"])
            )


def admin_exists():
    with get_db() as db:
        return db.execute(
            "SELECT 1 FROM Users WHERE role = 'admin' LIMIT 1"
        ).fetchone() is not None


def current_user():
    if not session.get("user_id"):
        return None
    with get_db() as db:
        return db.execute(
            "SELECT id, username, role FROM Users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()


def login_required():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return None


LOGIN_STYLE = """
<style>
    * { box-sizing: border-box; }
    body { margin: 0; min-height: 100vh; display: grid; place-items: center;
           background: #101827; color: white; font-family: Arial, sans-serif; }
    .card { width: min(92%, 420px); background: #1d293d; padding: 28px;
            border-radius: 12px; box-shadow: 0 12px 35px #0006; }
    h2 { margin-top: 0; text-align: center; }
    p { color: #b9c9e2; line-height: 1.5; }
    label { display: block; margin: 14px 0 6px; }
    input { width: 100%; padding: 12px; border: 0; border-radius: 6px;
            font-size: 15px; }
    button, .linkbtn { display: block; width: 100%; margin-top: 16px;
            padding: 12px; border: 0; border-radius: 6px; background: #397cff;
            color: white; font-size: 15px; text-align: center; cursor: pointer;
            text-decoration: none; }
    a { color: #8eb5ff; }
    .error { background: #6e2929; padding: 10px; border-radius: 6px; }
    .small { text-align: center; margin-top: 18px; }
</style>
"""


def auth_page(title, body):
    return render_template_string(
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>{{ title }}</title>" + LOGIN_STYLE +
        "</head><body><main class='card'><h2>{{ title }}</h2>" +
        body + "</main></body></html>",
        title=title
    )


# Filled in BEFORE the server starts (see the bottom of the file)
G = None
PAGE_HTML = ""


# ---------------- LOAD ROAD NETWORK ----------------

def find_graph_file():
    """Look for hargeisa.graphml in the usual places."""
    home = os.path.expanduser("~")

    folders = [
        BASE_DIR,                                   # beside this script
        os.getcwd(),                                # folder the script was started from
        os.path.join(home, "Downloads"),
        os.path.join(home, "Desktop"),
        os.path.join(home, "Documents"),
        os.path.join(home, "OneDrive", "Desktop"),
        os.path.join(home, "OneDrive", "Documents"),
        home,
    ]

    checked = set()

    for folder in folders:
        folder = os.path.abspath(folder)

        if folder in checked:
            continue
        checked.add(folder)

        path = os.path.join(folder, "hargeisa.graphml")

        if os.path.isfile(path):
            return path

    return None


def download_graph():
    """One-time download. The file is saved beside this script and reused forever."""
    print("", flush=True)
    print("hargeisa.graphml was not found on this computer.", flush=True)
    print("Downloading the Hargeisa road network ONE TIME (needs internet, may take a few minutes)...", flush=True)

    graph = ox.graph_from_point(
        CENTER_POINT,
        dist=GRAPH_DIST,
        network_type="drive",
        simplify=True
    )

    graph = ox.add_edge_speeds(graph)
    graph = ox.add_edge_travel_times(graph)

    ox.save_graphml(graph, GRAPH_FILE)

    print(f"Saved to: {GRAPH_FILE}", flush=True)
    print("From now on the app starts quickly and uses the saved roads.", flush=True)

    return GRAPH_FILE


def load_graph():
    path = find_graph_file()

    if path:
        print(f"Loading saved Hargeisa road network from:\n  {path}", flush=True)
    else:
        path = download_graph()

    graph = ox.load_graphml(path)

    first_edge = next(iter(graph.edges(data=True)), None)

    if first_edge is None:
        raise ValueError(
            f"The road file contains no roads:\n  {path}\n"
            "Delete it and run the script again to download a fresh copy."
        )

    if "length" not in first_edge[2]:
        raise ValueError(
            f"The road file is missing road lengths:\n  {path}\n"
            "Delete it and run the script again to download a fresh copy."
        )

    # Older files may lack travel times; work them out so routing still works.
    if "travel_time" not in first_edge[2]:
        print("Adding travel times to the road network...", flush=True)
        graph = ox.add_edge_speeds(graph)
        graph = ox.add_edge_travel_times(graph)

    print("Road network ready.", flush=True)
    return graph


# ---------------- PREPARE HOSPITALS ----------------

def prepare_hospitals(graph):
    """Match every hospital to its nearest road node once, so searches are fast."""
    nodes = ox.distance.nearest_nodes(
        graph,
        X=[h["lon"] for h in HOSPITALS],
        Y=[h["lat"] for h in HOSPITALS]
    )

    for hospital, node in zip(HOSPITALS, nodes):
        hospital["node"] = int(node)

    print(f"Hospitals ready: {len(HOSPITALS)}", flush=True)


# ---------------- ROUTE GEOMETRY ----------------

def route_to_coords(route):
    """Turn a list of road nodes into [lon, lat] points that follow the real road shape."""

    if len(route) == 1:
        node = G.nodes[route[0]]
        return [[round(float(node["x"]), 5), round(float(node["y"]), 5)]]

    points = []

    for u, v in zip(route[:-1], route[1:]):

        # If there are parallel roads between u and v, use the fastest one
        edge = min(
            G[u][v].values(),
            key=lambda d: d.get("travel_time", float("inf"))
        )

        geometry = edge.get("geometry")

        if geometry is not None:
            segment = list(geometry.coords)

            # Make sure the segment runs from u to v
            ux, uy = G.nodes[u]["x"], G.nodes[u]["y"]
            d_first = (segment[0][0] - ux) ** 2 + (segment[0][1] - uy) ** 2
            d_last = (segment[-1][0] - ux) ** 2 + (segment[-1][1] - uy) ** 2

            if d_first > d_last:
                segment.reverse()
        else:
            segment = [
                (G.nodes[u]["x"], G.nodes[u]["y"]),
                (G.nodes[v]["x"], G.nodes[v]["y"])
            ]

        points.extend(segment)

    return [[round(float(p[0]), 5), round(float(p[1]), 5)] for p in points]


# ---------------- WEB PAGE ----------------

HTML = r"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Smart Ambulance Routing - Hargeisa</title>

    <meta name="viewport" content="width=device-width, initial-scale=1">

    <link rel="stylesheet" href="https://unpkg.com/maplibre-gl@5.23.0/dist/maplibre-gl.css">
    <script src="https://unpkg.com/maplibre-gl@5.23.0/dist/maplibre-gl.js"></script>

    <style>
        body {
            margin: 0;
            font-family: Arial, sans-serif;
            background: #101827;
            color: white;
        }

        header {
            background: #1d293d;
            padding: 12px;
            text-align: center;
        }

        header h2 {
            margin: 0;
            font-size: 20px;
        }

        header p {
            margin: 4px 0 0;
            font-size: 13px;
            color: #9db4d8;
        }

        .container {
            max-width: 900px;
            margin: 0 auto;
            padding: 12px;
        }

        .status {
            margin: 4px 0 10px;
            color: #8eb5ff;
            font-size: 14px;
        }

        /* ---- the map: compact, with big easy buttons ---- */

        #mapWrap {
            position: relative;
            background: #050b16;
            border-radius: 10px;
            overflow: hidden;
        }

        #map {
            width: 100%;
            height: clamp(280px, 40vh, 400px);
            background: #050b16;
        }

        #mapWrap:fullscreen #map { height: 100vh; }
        #mapWrap:-webkit-full-screen #map { height: 100vh; }

        .mapbtns {
            position: absolute;
            top: 10px;
            left: 10px;
            display: flex;
            flex-direction: column;
            gap: 6px;
            z-index: 2;
        }

        .mapbtns button {
            background: rgba(16, 24, 39, 0.88);
            color: white;
            border: 1px solid #397cff;
            border-radius: 6px;
            padding: 7px 10px;
            font-size: 13px;
            cursor: pointer;
            text-align: left;
            margin: 0;
        }

        .mapbtns button:hover {
            background: #397cff;
        }

        .hint {
            margin: 6px 2px 0;
            font-size: 12px;
            color: #7f93b5;
        }

        /* ---- markers ---- */

        .hosp-marker {
            width: 24px;
            height: 24px;
            border-radius: 50%;
            background: #e53935;
            border: 2px solid white;
            color: white;
            font-weight: bold;
            font-size: 17px;
            line-height: 20px;
            text-align: center;
            cursor: pointer;
            box-shadow: 0 0 4px rgba(0, 0, 0, 0.7);
        }

        .hosp-marker.selected {
            background: #1faa59;
            width: 30px;
            height: 30px;
            line-height: 26px;
            font-size: 21px;
        }

        .you-marker {
            width: 16px;
            height: 16px;
            border-radius: 50%;
            background: #1e90ff;
            border: 3px solid white;
            animation: pulse 1.8s infinite;
        }

        @keyframes pulse {
            0%   { box-shadow: 0 0 0 0 rgba(30, 144, 255, 0.7); }
            70%  { box-shadow: 0 0 0 18px rgba(30, 144, 255, 0); }
            100% { box-shadow: 0 0 0 0 rgba(30, 144, 255, 0); }
        }

        /* ---- search and results ---- */

        h3 {
            margin: 16px 0 6px;
        }

        .searchrow {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }

        input, button {
            padding: 11px;
            border-radius: 6px;
            border: none;
            font-size: 15px;
        }

        input {
            flex: 1 1 220px;
        }

        button {
            background: #397cff;
            color: white;
            cursor: pointer;
        }

        .hospital {
            background: #1d293d;
            padding: 10px 12px;
            margin: 8px 0;
            border-radius: 7px;
            overflow: hidden;
        }

        .hospital button {
            float: right;
            padding: 8px 12px;
            font-size: 14px;
        }

        .fastest {
            background: #1faa59;
            color: white;
            padding: 2px 8px;
            border-radius: 10px;
            font-size: 12px;
            margin-left: 8px;
        }
    </style>
</head>

<body>

<header>
    <h2>Smart Ambulance Routing System</h2>
    <p>Hargeisa, Somaliland</p>
</header>

<div class="container">

    <div class="status" id="status">
        Ready | __HOSPITAL_COUNT__ hospitals loaded.
    </div>

    <div id="mapWrap">
        <div id="map"></div>

        <div class="mapbtns">
            <button id="btnGlobe">🌍 Globe view</button>
            <button id="btnBase">🛰 Satellite</button>
            <button id="btnReset">🎯 Reset view</button>
        </div>
    </div>

    <div class="hint">
        Drag to move &middot; scroll or use + / &minus; to zoom &middot; Ctrl + drag (or right-drag) to tilt and rotate
    </div>

    <h3>Find a Hospital</h3>

    <div class="searchrow">
        <input
            id="location"
            type="text"
            placeholder="Enter your location in Hargeisa"
        >

        <button onclick="findHospitals()">Search</button>
        <button onclick="getGPS(false)">Use My GPS</button>
    </div>

    <div id="results"></div>

</div>

<script>

if (typeof maplibregl === "undefined") {
    document.getElementById("status").innerText =
        "Could not load the map engine. Check your internet connection and reload the page.";
    throw new Error("MapLibre did not load");
}

const HOSPITALS = __HOSPITALS_JSON__;
const HARGEISA = [44.0770, 9.5624];          // [longitude, latitude]
const READY_TEXT = "Ready | __HOSPITAL_COUNT__ hospitals loaded.";
const EMPTY = {type: "FeatureCollection", features: []};

let currentLocation = null;
let currentAccuracy = null;
let lastBounds = null;

let mapReady = false;
const readyQueue = [];

let isGlobe = true;
let showSatellite = true;

// ---------------- THE MAP ----------------

const map = new maplibregl.Map({
    container: "map",
    center: HARGEISA,
    zoom: 1.7,                      // starts zoomed out: you see the whole globe
    maxZoom: 19,
    attributionControl: {compact: true},
    style: {
        version: 8,
        sources: {
            satellite: {
                type: "raster",
                tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
                tileSize: 256,
                maxzoom: 17,
                attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"
            },
            labels: {
                type: "raster",
                tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"],
                tileSize: 256,
                maxzoom: 17,
                attribution: "Esri"
            },
            streets: {
                type: "raster",
                tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
                tileSize: 256,
                maxzoom: 19,
                attribution: "&copy; OpenStreetMap contributors"
            }
        },
        layers: [
            {id: "background", type: "background", paint: {"background-color": "#0b1d33"}},
            {id: "satellite", type: "raster", source: "satellite"},
            {id: "streets", type: "raster", source: "streets", layout: {visibility: "none"}},
            {id: "labels", type: "raster", source: "labels"}
        ]
    }
});

// Make it a globe
map.on("style.load", function() {
    map.setProjection({type: "globe"});
});

// Easy navigation controls
map.addControl(new maplibregl.NavigationControl({visualizePitch: true}), "top-right");
map.addControl(new maplibregl.FullscreenControl({container: document.getElementById("mapWrap")}), "top-right");
map.addControl(new maplibregl.ScaleControl({maxWidth: 100, unit: "metric"}), "bottom-left");

function whenReady(fn) {
    if (mapReady) {
        fn();
    } else {
        readyQueue.push(fn);
    }
}

// Hospital markers
const hospitalMarkers = HOSPITALS.map(function(hospital) {

    const el = document.createElement("div");
    el.className = "hosp-marker";
    el.textContent = "+";

    const marker = new maplibregl.Marker({element: el})
        .setLngLat([hospital.lon, hospital.lat])
        .setPopup(new maplibregl.Popup({offset: 18}).setText(hospital.name))
        .addTo(map);

    return {hospital: hospital, el: el, marker: marker};
});

// Animated route line (marching dashes)
const dashSequence = [
    [0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0],
    [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]
];
let dashStep = 0;

function animateRoute(timestamp) {
    const step = Math.floor((timestamp / 60) % dashSequence.length);

    if (step !== dashStep && map.getLayer("route-dash")) {
        map.setPaintProperty("route-dash", "line-dasharray", dashSequence[step]);
        dashStep = step;
    }

    requestAnimationFrame(animateRoute);
}

map.on("load", function() {

    map.addSource("route", {type: "geojson", data: EMPTY});
    map.addSource("accuracy", {type: "geojson", data: EMPTY});

    map.addLayer({
        id: "accuracy-fill",
        type: "fill",
        source: "accuracy",
        paint: {"fill-color": "#1e90ff", "fill-opacity": 0.15}
    });

    map.addLayer({
        id: "accuracy-line",
        type: "line",
        source: "accuracy",
        paint: {"line-color": "#1e90ff", "line-width": 1}
    });

    map.addLayer({
        id: "route-casing",
        type: "line",
        source: "route",
        layout: {"line-join": "round", "line-cap": "round"},
        paint: {"line-color": "#ffffff", "line-width": 9, "line-opacity": 0.9}
    });

    map.addLayer({
        id: "route-line",
        type: "line",
        source: "route",
        layout: {"line-join": "round", "line-cap": "round"},
        paint: {"line-color": "#1e90ff", "line-width": 6}
    });

    map.addLayer({
        id: "route-dash",
        type: "line",
        source: "route",
        layout: {"line-join": "round", "line-cap": "butt"},
        paint: {"line-color": "#ffffff", "line-width": 2.5, "line-dasharray": dashSequence[0]}
    });

    mapReady = true;
    requestAnimationFrame(animateRoute);

    if (readyQueue.length > 0) {
        readyQueue.splice(0).forEach(function(fn) { fn(); });
    } else {
        // Nothing to show yet: fly in from the globe down to Hargeisa
        map.flyTo({center: HARGEISA, zoom: 12.2, duration: 4500, essential: true});
    }
});

// ---------------- MAP BUTTONS ----------------

document.getElementById("btnGlobe").onclick = function() {
    isGlobe = !isGlobe;
    map.setProjection({type: isGlobe ? "globe" : "mercator"});
    this.textContent = isGlobe ? "🌍 Globe view" : "🗺 Flat view";
};

document.getElementById("btnBase").onclick = function() {
    if (!mapReady) { return; }

    showSatellite = !showSatellite;

    map.setLayoutProperty("satellite", "visibility", showSatellite ? "visible" : "none");
    map.setLayoutProperty("labels", "visibility", showSatellite ? "visible" : "none");
    map.setLayoutProperty("streets", "visibility", showSatellite ? "none" : "visible");

    this.textContent = showSatellite ? "🛰 Satellite" : "🗺 Streets";
};

document.getElementById("btnReset").onclick = function() {
    if (lastBounds) {
        map.fitBounds(lastBounds, {padding: 50, maxZoom: 16, duration: 1500});
    } else {
        map.flyTo({center: HARGEISA, zoom: 12.2, duration: 2500});
    }
    map.easeTo({bearing: 0, pitch: 0});
};

// ---------------- HELPERS ----------------

function esc(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function setStatus(text) {
    document.getElementById("status").innerText = text;
}

function circlePolygon(lon, lat, radius) {
    const points = [];
    const dLat = radius / 111320;
    const dLon = radius / (111320 * Math.cos(lat * Math.PI / 180));

    for (let i = 0; i <= 64; i++) {
        const angle = 2 * Math.PI * i / 64;
        points.push([lon + dLon * Math.cos(angle), lat + dLat * Math.sin(angle)]);
    }

    return {type: "Feature", geometry: {type: "Polygon", coordinates: [points]}, properties: {}};
}

// ---------------- YOUR LOCATION ----------------

let youMarker = null;

function setUserLocation(lon, lat, accuracy) {

    if (!youMarker) {
        const el = document.createElement("div");
        el.className = "you-marker";

        youMarker = new maplibregl.Marker({element: el})
            .setLngLat([lon, lat])
            .setPopup(new maplibregl.Popup({offset: 14}).setText("Your location"))
            .addTo(map);
    } else {
        youMarker.setLngLat([lon, lat]);
    }

    whenReady(function() {
        map.getSource("accuracy").setData(
            accuracy ? circlePolygon(lon, lat, Math.min(accuracy, 3000)) : EMPTY
        );
    });
}

// ---------------- FINDING HOSPITALS ----------------

// Ask the server for the nearest hospitals, then immediately show
// your location and the fastest route on the map.
async function requestHospitals(payload) {

    setStatus("Finding the fastest route...");

    let data;

    try {
        const response = await fetch("/find", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload)
        });
        data = await response.json();
    } catch (error) {
        setStatus(READY_TEXT);
        alert("Could not reach the server.");
        return;
    }

    if (data.error) {
        setStatus(READY_TEXT);
        alert(data.error);
        return;
    }

    currentLocation = data.location;      // [lat, lon]

    setUserLocation(currentLocation[1], currentLocation[0], currentAccuracy);
    showHospitals(data.hospitals);
    selectHospital(0);
}

async function findHospitals() {

    const location = document.getElementById("location").value.trim();

    if (!location) {
        alert("Please enter your location.");
        return;
    }

    currentAccuracy = null;

    await requestHospitals({location: location});
}

function getGPS(auto) {

    if (!navigator.geolocation) {
        setStatus("GPS is not supported by this browser. Type your location below.");
        if (!auto) {
            alert("GPS is not supported by your browser.");
        }
        return;
    }

    setStatus("Finding your location...");

    navigator.geolocation.getCurrentPosition(

        async function(position) {

            currentAccuracy = position.coords.accuracy;

            await requestHospitals({
                latitude: position.coords.latitude,
                longitude: position.coords.longitude
            });
        },

        function() {
            setStatus("Location not available. Type your location below, or press Use My GPS.");

            if (!auto) {
                alert("Could not access your location. Allow location permission in Chrome.");
            }
        },

        {enableHighAccuracy: true, timeout: 15000, maximumAge: 0}
    );
}

function showHospitals(list) {

    let html = "<h3>Nearest Hospitals</h3>";

    list.forEach(function(hospital, index) {

        html += `
            <div class="hospital">
                <b>${esc(hospital.name)}</b>${index === 0 ? '<span class="fastest">FASTEST</span>' : ""}
                <button onclick="selectHospital(${index})">
                    Show Route
                </button>
                <div>Route distance: ${hospital.distance} km | Estimated time: ${hospital.minutes} minutes</div>
            </div>
        `;
    });

    document.getElementById("results").innerHTML = html;

    window.nearbyHospitals = list;
}

function selectHospital(index) {

    const hospital = window.nearbyHospitals[index];

    // Highlight the chosen hospital on the map
    hospitalMarkers.forEach(function(item) {
        const isChosen =
            item.hospital.name === hospital.name &&
            Math.abs(item.hospital.lat - hospital.lat) < 1e-9;

        item.el.classList.toggle("selected", isChosen);
    });

    // Draw the route and zoom so you and the hospital are both in view
    whenReady(function() {

        map.getSource("route").setData({
            type: "Feature",
            geometry: {type: "LineString", coordinates: hospital.route},
            properties: {}
        });

        const bounds = new maplibregl.LngLatBounds();
        hospital.route.forEach(function(point) { bounds.extend(point); });

        lastBounds = bounds;

        map.fitBounds(bounds, {padding: 50, maxZoom: 16, duration: 2000});
    });

    setStatus(
        (index === 0 ? "Fastest route" : "Route") + " to " + hospital.name +
        ": " + hospital.distance + " km | Estimated time: " +
        hospital.minutes + " minutes"
    );
}

document.getElementById("location").addEventListener("keydown", function(event) {
    if (event.key === "Enter") {
        findHospitals();
    }
});

// Find your location automatically as soon as the page opens.
getGPS(true);

</script>

</body>
</html>
"""


def build_page():
    hospitals_json = json.dumps([
        {"name": h["name"], "lat": h["lat"], "lon": h["lon"]}
        for h in HOSPITALS
    ]).replace("</", "<\\/")

    return (
        HTML
        .replace("__HOSPITALS_JSON__", hospitals_json)
        .replace("__HOSPITAL_COUNT__", str(len(HOSPITALS)))
    )



@app.route("/")
def home():
    if not admin_exists():
        return redirect(url_for("setup_admin"))
    if session.get("user_id"):
        return redirect(url_for("map_page"))
    return redirect(url_for("login"))


@app.route("/setup-admin", methods=["GET", "POST"])
def setup_admin():
    if admin_exists():
        return redirect(url_for("login"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if len(username) < 3 or len(password) < 8:
            error = "Username must have at least 3 characters and password at least 8."
        elif password != confirm:
            error = "The passwords do not match."
        else:
            try:
                with get_db() as db:
                    cursor = db.execute(
                        """INSERT INTO Users (username, password_hash, role, created_at)
                           VALUES (?, ?, 'admin', ?)""",
                        (username, generate_password_hash(password),
                         datetime.now(timezone.utc).isoformat())
                    )
                    session["user_id"] = cursor.lastrowid
                    session["username"] = username
                    session["role"] = "admin"
                return redirect(url_for("admin_dashboard"))
            except sqlite3.IntegrityError:
                error = "That username is already in use."
    else:
        error = ""

    body = """
    <p>This is the first run. Create your administrator account.</p>
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    <form method="post">
      <label>Admin username</label><input name="username" required minlength="3">
      <label>Password (minimum 8 characters)</label><input type="password" name="password" required minlength="8">
      <label>Confirm password</label><input type="password" name="confirm" required>
      <button type="submit">Create Admin Account</button>
    </form>
    """
    return auth_page("Set Up Administrator", body), 200, {"Cache-Control": "no-store"}


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if len(username) < 3 or len(password) < 8:
            error = "Username must have at least 3 characters and password at least 8."
        elif password != confirm:
            error = "The passwords do not match."
        else:
            try:
                with get_db() as db:
                    cursor = db.execute(
                        """INSERT INTO Users (username, password_hash, role, created_at)
                           VALUES (?, ?, 'user', ?)""",
                        (username, generate_password_hash(password),
                         datetime.now(timezone.utc).isoformat())
                    )
                    session.clear()
                    session["user_id"] = cursor.lastrowid
                    session["username"] = username
                    session["role"] = "user"
                return redirect(url_for("map_page"))
            except sqlite3.IntegrityError:
                error = "That username is already taken."
    else:
        error = ""

    body = """
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    <form method="post">
      <label>Username</label><input name="username" required minlength="3">
      <label>Password (minimum 8 characters)</label><input type="password" name="password" required minlength="8">
      <label>Confirm password</label><input type="password" name="confirm" required>
      <button type="submit">Create User Account</button>
    </form>
    <div class="small">Already registered? <a href="/login">Log in</a></div>
    """
    return auth_page("Create Account", body)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("map_page"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute(
                "SELECT * FROM Users WHERE username = ?", (username,)
            ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "map_page"))

        error = "Incorrect username or password."
    else:
        error = ""

    body = """
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    <form method="post">
      <label>Username</label><input name="username" required>
      <label>Password</label><input type="password" name="password" required>
      <button type="submit">Log In</button>
    </form>
    <div class="small">New user? <a href="/register">Create an account</a></div>
    """
    return auth_page("Smart Ambulance System Login", body)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/map")
def map_page():
    check = login_required()
    if check:
        return check
    user = current_user()
    if user and user["role"] == "admin":
        account_bar = (
            '<div style="background:#1d293d;padding:9px 14px;text-align:right;'
            'font:14px Arial;color:#dce8ff;">Admin: ' +
            str(user["username"]) +
            ' | <a style="color:#8eb5ff" href="/admin">Dashboard</a>'
            ' | <a style="color:#8eb5ff" href="/logout">Log out</a></div>'
        )
    else:
        account_bar = (
            '<div style="background:#1d293d;padding:9px 14px;text-align:right;'
            'font:14px Arial;color:#dce8ff;">User: ' +
            str(user["username"] if user else "") +
            ' | <a style="color:#8eb5ff" href="/history">My History</a>'
            ' | <a style="color:#8eb5ff" href="/logout">Log out</a></div>'
        )
    page = PAGE_HTML.replace("<body>", "<body>\n" + account_bar, 1)
    return Response(page, mimetype="text/html")


@app.route("/history")
def user_history():
    check = login_required()
    if check:
        return check
    user = current_user()
    with get_db() as db:
        searches = db.execute(
            """SELECT searched_location, created_at FROM Search_History
               WHERE user_id = ? ORDER BY id DESC LIMIT 50""",
            (user["id"],)
        ).fetchall()
        routes = db.execute(
            """SELECT hospital_name, distance_km, estimated_minutes, created_at
               FROM Routes WHERE user_id = ? ORDER BY id DESC LIMIT 50""",
            (user["id"],)
        ).fetchall()

    body = """
    <p>Signed in as {{ username }} | <a href="/map">Back to map</a> |
       <a href="/logout">Log out</a></p>
    <h3>Recent searches</h3>
    {% for item in searches %}
      <p>{{ item.searched_location }} <small>— {{ item.created_at }}</small></p>
    {% else %}<p>No searches yet.</p>{% endfor %}
    <h3>Route history</h3>
    {% for item in routes %}
      <p>{{ item.hospital_name }} — {{ item.distance_km }} km,
         {{ item.estimated_minutes }} min <small>— {{ item.created_at }}</small></p>
    {% else %}<p>No routes yet.</p>{% endfor %}
    """
    return auth_page("My Activity", body), 200, {"Cache-Control": "no-store"}


@app.route("/admin")
def admin_dashboard():
    check = login_required()
    if check:
        return check
    user = current_user()
    if not user or user["role"] != "admin":
        return "Access denied: administrator account required.", 403

    with get_db() as db:
        users = db.execute(
            "SELECT id, username, role, created_at FROM Users ORDER BY id"
        ).fetchall()
        hospitals = db.execute(
            "SELECT name, lat, lon FROM Hospitals ORDER BY name"
        ).fetchall()
        searches = db.execute(
            """SELECT Users.username, Search_History.searched_location,
                      Search_History.created_at
               FROM Search_History JOIN Users ON Users.id = Search_History.user_id
               ORDER BY Search_History.id DESC LIMIT 100"""
        ).fetchall()
        routes = db.execute(
            """SELECT Users.username, Routes.hospital_name, Routes.distance_km,
                      Routes.estimated_minutes, Routes.created_at
               FROM Routes JOIN Users ON Users.id = Routes.user_id
               ORDER BY Routes.id DESC LIMIT 100"""
        ).fetchall()

    body = """
    <p>Administrator: {{ username }} |
       <a href="/map">Open map</a> | <a href="/logout">Log out</a></p>
    <h3>Users ({{ users|length }})</h3>
    {% for u in users %}
      <p>{{ u.username }} — {{ u.role }} — {{ u.created_at }}</p>
    {% endfor %}
    <h3>Hospitals stored in SQLite ({{ hospitals|length }})</h3>
    {% for h in hospitals %}
      <p>{{ h.name }} — {{ h.lat }}, {{ h.lon }}</p>
    {% endfor %}
    <h3>Recent searches</h3>
    {% for s in searches %}
      <p>{{ s.username }} searched {{ s.searched_location }} — {{ s.created_at }}</p>
    {% else %}<p>No searches yet.</p>{% endfor %}
    <h3>Recent routes</h3>
    {% for r in routes %}
      <p>{{ r.username }} → {{ r.hospital_name }}:
         {{ r.distance_km }} km, {{ r.estimated_minutes }} min — {{ r.created_at }}</p>
    {% else %}<p>No routes yet.</p>{% endfor %}
    """
    return auth_page("Administrator Dashboard", body), 200, {"Cache-Control": "no-store"}


# ---------------- FIND NEAREST HOSPITALS + ROUTES ----------------

@app.route("/find", methods=["POST"])
def find_hospitals():

    if not session.get("user_id"):
        return jsonify({"error": "Please log in to use the map."}), 401

    data = request.get_json(silent=True) or {}

    try:

        if "latitude" in data and "longitude" in data:
            lat = float(data["latitude"])
            lon = float(data["longitude"])

        else:
            location_name = str(data.get("location", "")).strip()

            if not location_name:
                return jsonify({"error": "Enter a location."}), 400

            try:
                lat, lon = ox.geocode(location_name + ", Hargeisa, Somaliland")
            except Exception:
                return jsonify({
                    "error": "Location not found. Try a different name (this search needs an internet connection)."
                }), 404

        if "latitude" in data and "longitude" in data:
            search_label = f"GPS location ({lat:.5f}, {lon:.5f})"
        else:
            search_label = location_name

        with get_db() as db:
            db.execute(
                "INSERT INTO Search_History (user_id, searched_location, created_at) VALUES (?, ?, ?)",
                (session["user_id"], search_label, datetime.now(timezone.utc).isoformat())
            )

        user_node, off_map_m = ox.distance.nearest_nodes(G, lon, lat, return_dist=True)

        # A laptop's location can be wrong by many kilometres.
        if off_map_m > 2000:
            return jsonify({
                "error": (
                    f"Your location is about {off_map_m / 1000:.1f} km outside the "
                    "Hargeisa map, so it is probably not accurate. "
                    "Type your location in Hargeisa instead."
                )
            }), 400

        # One search from the user's position gives the travel time to every
        # hospital at once (much faster than one search per hospital).
        times = nx.single_source_dijkstra_path_length(
            G,
            user_node,
            weight="travel_time"
        )

        reachable = [
            (times[hospital["node"]], hospital)
            for hospital in HOSPITALS
            if hospital["node"] in times
        ]

        if not reachable:
            return jsonify({"error": "No reachable hospitals found."}), 404

        reachable.sort(key=lambda item: item[0])

        results = []

        for travel_time, hospital in reachable[:5]:

            route = nx.shortest_path(
                G,
                user_node,
                hospital["node"],
                weight="travel_time"
            )

            distance = nx.path_weight(
                G,
                route,
                weight="length"
            ) / 1000

            # Start exactly at the user, end exactly at the hospital
            coordinates = (
                [[round(lon, 5), round(lat, 5)]]
                + route_to_coords(route)
                + [[round(hospital["lon"], 5), round(hospital["lat"], 5)]]
            )

            results.append({
                "name": hospital["name"],
                "lat": hospital["lat"],
                "lon": hospital["lon"],
                "distance": round(distance, 2),
                "minutes": round(travel_time / 60, 1),
                "route": coordinates
            })

        # Save the returned route options so the user and admin can review history.
        with get_db() as db:
            for item in results:
                db.execute(
                    """INSERT INTO Routes
                       (user_id, hospital_name, start_lat, start_lon,
                        distance_km, estimated_minutes, route_json, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        session["user_id"], item["name"], lat, lon,
                        item["distance"], item["minutes"],
                        json.dumps(item["route"]),
                        datetime.now(timezone.utc).isoformat()
                    )
                )

        return jsonify({
            "location": [lat, lon],
            "hospitals": results
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------------- OPEN CHROME ----------------

def open_browser():
    url = f"http://127.0.0.1:{PORT}"

    chrome_paths = [
        os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]

    chrome = next((p for p in chrome_paths if os.path.isfile(p)), None)

    if chrome:
        subprocess.Popen([chrome, url])
    else:
        webbrowser.open(url)


# ---------------- START APPLICATION ----------------

if __name__ == "__main__":

    # Load EVERYTHING first. The server and Chrome only start after this
    # finishes, so the page is fully ready the moment it opens.
    try:
        init_database()
        print(f"SQLite database ready: {DATABASE_FILE}", flush=True)
        G = load_graph()
        prepare_hospitals(G)
        PAGE_HTML = build_page()

    except Exception:
        print("\n" + "=" * 60)
        print("ERROR while loading data. The server was NOT started.")
        print("=" * 60 + "\n")
        traceback.print_exc()
        input("\nPress Enter to close...")
        sys.exit(1)

    print("\nEverything is ready!", flush=True)
    print(f"Opening Chrome at http://127.0.0.1:{PORT}", flush=True)
    print("Keep this window open while you use the app. Press Ctrl+C to stop.\n", flush=True)

    threading.Timer(1.0, open_browser).start()

    try:
        app.run(
            host="127.0.0.1",
            port=PORT,
            debug=False,
            use_reloader=False,
            threaded=True
        )

    except OSError as e:
        print(f"\nCould not start the server on port {PORT}: {e}")
        print("Another program is probably using that port. Change PORT near the top and try again.")
        input("\nPress Enter to close...")
