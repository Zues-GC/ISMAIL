from flask import Flask, request
import osmnx as ox
import networkx as nx
import folium
from folium.plugins import AntPath
import os
import webbrowser
import threading

app = Flask(__name__)

CENTER_POINT = (9.5624, 44.0770)
GRAPH_FILE = "hargeisa.graphml"

# -------------------------------------------------
# LOAD OR DOWNLOAD ROAD NETWORK (ONCE)
# -------------------------------------------------
if os.path.exists(GRAPH_FILE):
    print("Loading saved road network...")
    G = ox.load_graphml(GRAPH_FILE)
else:
    print("Downloading road network (first time only)...")
    G = ox.graph_from_point(CENTER_POINT, dist=5000, network_type="drive")
    G = ox.add_edge_speeds(G)
    G = ox.add_edge_travel_times(G)
    ox.save_graphml(G, GRAPH_FILE)
    print("Road network saved.")

print("Road network ready!")

# -------------------------------------------------
# LOAD ALL HOSPITALS ONCE (FAST)
# -------------------------------------------------
print("Loading hospitals in Hargeisa...")
tags = {"amenity": "hospital"}
hospitals = ox.features_from_place(
    "Hargeisa, Somaliland",
    tags=tags
)

hospitals = hospitals[hospitals.geometry.type == "Point"]

hospital_data = []

for _, hospital in hospitals.iterrows():
    hospital_point = (hospital.geometry.y, hospital.geometry.x)
    hospital_name = hospital.get("name", "Unnamed Hospital")
    hospital_node = ox.distance.nearest_nodes(G, hospital_point[1], hospital_point[0])

    hospital_data.append({
        "name": hospital_name,
        "point": hospital_point,
        "node": hospital_node
    })

print("Hospitals loaded.")

# -------------------------------------------------
# MAIN ROUTE
# -------------------------------------------------
@app.route("/", methods=["GET", "POST"])
def home():

    if request.method == "POST":

        lat = request.form.get("lat")
        lon = request.form.get("lon")
        location_name = request.form.get("location")
        selected_index = request.form.get("hospital_choice")

        # -------------------------------------------------
        # GET USER LOCATION
        # -------------------------------------------------
        if lat and lon:
            origin_point = (float(lat), float(lon))
        else:
            try:
                origin_point = ox.geocode(location_name + ", Hargeisa, Somaliland")
            except:
                return "<h2>Location not found.</h2><a href='/'>Back</a>"

        origin_node = ox.distance.nearest_nodes(G, origin_point[1], origin_point[0])

        # -------------------------------------------------
        # CALCULATE DISTANCE TO ALL HOSPITALS
        # -------------------------------------------------
        hospital_times = []

        for hospital in hospital_data:
            try:
                travel_time = nx.shortest_path_length(
                    G,
                    origin_node,
                    hospital["node"],
                    weight="travel_time"
                )
                hospital_times.append((
                    travel_time,
                    hospital["point"],
                    hospital["node"],
                    hospital["name"]
                ))
            except:
                continue

        if not hospital_times:
            return "<h2>No reachable hospitals found.</h2><a href='/'>Back</a>"

        hospital_times.sort(key=lambda x: x[0])
        top_3 = hospital_times[:3]

        # -------------------------------------------------
        # IF USER HAS NOT CHOSEN HOSPITAL
        # -------------------------------------------------
        if selected_index is None:

            hospital_options = ""
            for i, (time, point, node, name) in enumerate(top_3):
                hospital_options += f"""
                <input type="radio" name="hospital_choice" value="{i}" required>
                🏥 {name} - ⏱ {time/60:.1f} minutes<br><br>
                """

            return f"""
            <html>
            <body style="text-align:center; font-family:Arial;">
                <h2>Select Hospital</h2>
                <form method="POST">
                    <input type="hidden" name="lat" value="{origin_point[0]}">
                    <input type="hidden" name="lon" value="{origin_point[1]}">
                    {hospital_options}
                    <button type="submit">Confirm Route</button>
                </form>
            </body>
            </html>
            """

        # -------------------------------------------------
        # USER SELECTED HOSPITAL
        # -------------------------------------------------
        selected_index = int(selected_index)
        best_time, best_point, best_node, best_name = top_3[selected_index]

        route = nx.shortest_path(G, origin_node, best_node, weight="travel_time")
        route_coords = [(G.nodes[node]['y'], G.nodes[node]['x']) for node in route]

        route_length = nx.shortest_path_length(
            G,
            origin_node,
            best_node,
            weight="length"
        ) / 1000

        route_time = best_time / 60

        # -------------------------------------------------
        # CREATE SATELLITE MAP
        # -------------------------------------------------
        route_map = folium.Map(location=origin_point, zoom_start=15, tiles=None)

        folium.TileLayer(
            tiles="https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
            attr="Google",
            name="Satellite"
        ).add_to(route_map)

        AntPath(route_coords, color="red", weight=6).add_to(route_map)

        folium.Marker(
            origin_point,
            popup="📍 Your Location",
            icon=folium.Icon(color="blue")
        ).add_to(route_map)

        folium.Marker(
            best_point,
            popup=f"🏥 {best_name}<br>⏱ {route_time:.1f} minutes",
            icon=folium.Icon(color="red")
        ).add_to(route_map)

        map_html = route_map.get_root().render()

        return f"""
        <html>
        <body style="text-align:center; font-family:Arial;">
            <h2>🚑 Route to {best_name}</h2>
            <p><strong>Distance:</strong> {route_length:.2f} km</p>
            <p><strong>Estimated Time:</strong> {route_time:.1f} minutes</p>
            {map_html}
            <br><br>
            <a href="/">🔄 Start Again</a>
        </body>
        </html>
        """

    # -------------------------------------------------
    # HOME PAGE
    # -------------------------------------------------
    return """
    <html>
    <body style="text-align:center; font-family:Arial; margin-top:100px;">
        <h1>🚑 Smart Ambulance Routing - Hargeisa</h1>

        <form method="POST" id="locationForm">
            <input type="text" name="location" placeholder="Enter location name">
            <input type="hidden" name="lat" id="lat">
            <input type="hidden" name="lon" id="lon">
            <br><br>
            <button type="submit">Find Fastest Route</button>
        </form>

        <br>
        <button onclick="getLocation()">📍 Use My Location</button>

        <script>
            function getLocation() {
                if (navigator.geolocation) {
                    navigator.geolocation.getCurrentPosition(function(position) {
                        document.getElementById("lat").value = position.coords.latitude;
                        document.getElementById("lon").value = position.coords.longitude;
                        document.getElementById("locationForm").submit();
                    });
                } else {
                    alert("Geolocation not supported.");
                }
            }
        </script>
    </body>
    </html>
    """

# -------------------------------------------------
# AUTO OPEN BROWSER
# -------------------------------------------------
def open_browser():
    webbrowser.open("http://127.0.0.1:5000")

if __name__ == "__main__":
    threading.Timer(1.5, open_browser).start()
    app.run(host="127.0.0.1", port=5000, debug=False)