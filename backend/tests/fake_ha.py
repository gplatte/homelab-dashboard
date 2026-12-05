"""A tiny stand-in for the Home Assistant REST API, for local UI work:
uvicorn tests.fake_ha:app --port 8123  then  HA_URL=http://127.0.0.1:8123 HA_TOKEN=x"""
from fastapi import FastAPI

app = FastAPI()


def s(eid, state, **attrs):
    return {"entity_id": eid, "state": state, "attributes": attrs, "last_changed": "2026-12-04T18:00:00+00:00"}


STATES = {x["entity_id"]: x for x in [
    s("person.alex", "home", friendly_name="Alex"),
    s("person.sam", "not_home", friendly_name="Sam"),
    s("light.living_room_lights", "on", friendly_name="Living Room Lights", brightness=200),
    s("light.primary_bedroom_lights", "off", friendly_name="Primary Bedroom Lights"),
    s("light.library_lights", "off", friendly_name="Library Lights"),
    s("light.living_room_christmas_tree", "on", friendly_name="Christmas Tree"),
    s("climate.living_room_thermostat", "heat", friendly_name="Thermostat", current_temperature=69, temperature=70, hvac_action="heating"),
    s("vacuum.living_room_vacuum", "docked", friendly_name="Rocky", battery_level=100),
    s("script.living_room_tv_on", "off", friendly_name="Living Room TV On"),
    s("script.living_room_tv_off", "off", friendly_name="Living Room TV Off"),
    s("script.living_room_lamp_tv_on", "off", friendly_name="Lamp and TV On"),
    s("script.living_room_lamp_tv_off", "off", friendly_name="Lamp and TV Off"),
    s("sensor.office_nas_cpu_utilization", "4", friendly_name="NAS CPU", unit_of_measurement="%"),
    s("sensor.office_nas_temperature", "41", friendly_name="NAS Temperature", unit_of_measurement="°C"),
    s("sensor.nas_drive_1_temperature", "36", friendly_name="NAS Drive 1", unit_of_measurement="°C"),
    s("sensor.office_router_download_speed", "212", friendly_name="Router Download", unit_of_measurement="Mbit/s"),
]}


@app.get("/api/states")
def states():
    return list(STATES.values())


@app.post("/api/services/{domain}/{service}")
def call(domain: str, service: str, body: dict):
    e = STATES[body["entity_id"]]
    if service == "toggle":
        e["state"] = "off" if e["state"] == "on" else "on"
    elif service == "set_temperature":
        e["attributes"]["temperature"] = body["temperature"]
    return []
