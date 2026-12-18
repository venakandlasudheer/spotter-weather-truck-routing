import React, { useMemo, useState } from "react";
import { MapContainer, TileLayer, Polyline, CircleMarker, Popup, useMap } from "react-leaflet";
import { Truck, MapPin, Clock3, Weight, Route, CloudRain, Wind, Snowflake, AlertTriangle, ArrowRight, LoaderCircle } from "lucide-react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
const colors = { low:"#16a36a", moderate:"#d69e22", high:"#e87932", severe:"#dc4b4b", no_travel:"#8b1e3f", unavailable:"#8b95a5" };
const label = s => (s || "").replace("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const fmtTime = v => new Date(v).toLocaleString([], { dateStyle:"medium", timeStyle:"short" });

function FitBounds({ routes }) {
  const map = useMap();
  React.useEffect(() => {
    const all = routes.flatMap(r => r.geometry);
    if (all.length) map.fitBounds(all, { padding:[30,30] });
  }, [routes, map]);
  return null;
}

function MapView({ routes, selected, forecastHour }) {
  const active = routes.find(r => r.id === selected) || routes[0];
  if (!active) return <div className="map-empty">Your route options will appear here.</div>;
  return <MapContainer center={active.geometry[0]} zoom={5} scrollWheelZoom className="map">
    <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
    <FitBounds routes={routes} />
    {routes.map(r => <Polyline key={r.id} positions={r.geometry} pathOptions={{ color:r.id===selected ? "#087f8c" : "#aab5c1", weight:r.id===selected ? 6 : 3, opacity:r.id===selected ? .95 : .55 }} />)}
    {active.checkpoints.map((c,i) => {
      const forecast = c.forecast?.[forecastHour];
      const forecastRisk = forecast?.risk || c.risk;
      const forecastWeather = forecast?.weather || c.weather;
      return <CircleMarker key={i} center={[c.lat,c.lon]} radius={7} pathOptions={{ color:"#fff", weight:2, fillColor:colors[forecastRisk], fillOpacity:.9 }}>
        <Popup><b>{label(forecastRisk)} risk at +{forecastHour}h</b><br/>Mile {c.mile.toFixed(1)} · Truck ETA {fmtTime(c.eta)}<br/>Wind: {forecastWeather?.wind_mph ?? "—"} mph<br/>Rain: {forecastWeather?.rain_in_hr ?? "—"} in/hr<br/>Snow: {forecastWeather?.snow_in_hr ?? "—"} in/hr</Popup>
      </CircleMarker>;
    })}
  </MapContainer>;
}

function Stat({ icon:Icon, name, value }) {
  return <div className="stat"><span className="stat-icon"><Icon size={16}/></span><div><small>{name}</small><strong>{value}</strong></div></div>;
}

export default function App() {
  const [form, setForm] = useState({ origin:"Chicago, IL", destination:"New York, NY", departure:new Date(Date.now()+3600000).toISOString().slice(0,16), load_weight_lb:"32000", spacing_miles:"25" });
  const [data, setData] = useState(null), [selected, setSelected] = useState(null), [forecastHour, setForecastHour] = useState(0);
  const [loading, setLoading] = useState(false), [error, setError] = useState("");
  const update = e => setForm({ ...form, [e.target.name]:e.target.value });
  async function submit(e) {
    e.preventDefault(); setLoading(true); setError(""); setData(null);
    try {
      const response = await fetch(`${API}/api/route-plan/`, { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({ ...form, load_weight_lb:Number(form.load_weight_lb), spacing_miles:Number(form.spacing_miles), departure:new Date(form.departure).toISOString() }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Unable to calculate routes.");
      setData(result); setSelected(result.routes[0]?.id || null); setForecastHour(0);
    } catch (err) { setError(err.message || "Request failed."); }
    finally { setLoading(false); }
  }
  const active = data?.routes.find(r => r.id === selected);
  const totals = useMemo(() => active ? [
    {label:"Severe miles",value:`${active.severe_miles} mi`},
    {label:"High miles",value:`${active.high_miles} mi`},
    {label:"Avg. risk score",value:`${active.average_risk_score}/4`},
    {label:"No-travel points",value:active.no_travel_checkpoints}
  ] : [], [active]);
  return <div className="app-shell">
    <header className="topbar"><div className="brand"><span className="brand-mark">●●●</span> spotter</div><div className="top-tag"><span className="live-dot"/> ROUTE SAFETY CONSOLE</div></header>
    <main>
      <section className="hero"><div><div className="eyebrow">WEATHER-AWARE TRUCK ROUTING</div><h1>Find the safer way<br/><em>to your destination.</em></h1><p>Compare alternate truck routes using forecast weather, load weight, and estimated arrival conditions at every checkpoint.</p></div><div className="hero-art"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="truck-emoji">🚛</div><div className="hero-chip">LIVE RISK MODEL <b>●</b></div></div></section>
      <section className="workspace">
        <aside className="panel form-panel">
          <div className="section-kicker">TRIP CONFIGURATION</div><h2>Plan your journey</h2><p className="muted">Enter trip details to generate three route options.</p>
          <form onSubmit={submit}>
            <label>Origin<div className="field"><MapPin size={17}/><input name="origin" value={form.origin} onChange={update} required placeholder="City, State"/></div></label>
            <label>Destination<div className="field"><MapPin size={17}/><input name="destination" value={form.destination} onChange={update} required placeholder="City, State"/></div></label>
            <label>Departure date & time<div className="field"><Clock3 size={17}/><input type="datetime-local" name="departure" value={form.departure} onChange={update} required/></div></label>
            <label>Load weight (lb)<div className="field"><Weight size={17}/><input type="number" min="0" step="1" name="load_weight_lb" value={form.load_weight_lb} onChange={update} required/></div></label>
            <label>Weather checkpoint interval</label><div className="segmented">{[10,25,50].map(n=><button type="button" className={Number(form.spacing_miles)===n?"chosen":""} onClick={()=>setForm({...form,spacing_miles:String(n)})} key={n}>{n} mi</button>)}</div>
            <button className="primary" disabled={loading}>{loading ? <><LoaderCircle className="spin" size={17}/> Calculating routes…</> : <>Generate route options <ArrowRight size={17}/></>}</button>
          </form>
          {error && <div className="error"><AlertTriangle size={17}/>{error}</div>}
          <div className="provider-note">ROUTING: OSRM · WEATHER: OPEN-METEO</div>
        </aside>
        <section className="results">
          <div className="results-head"><div><div className="section-kicker">ROUTE INTELLIGENCE</div><h2>Route comparison</h2></div>{data && <span className="result-count">{data.routes.length} OPTIONS GENERATED</span>}</div>
          {!data ? <div className="empty-state"><div className="empty-icon"><Route size={30}/></div><h3>Ready when you are</h3><p>Generate route options to see risk scores, weather checkpoints, and the recommended path.</p></div> : <>
            <div className="route-cards">{data.routes.map(r=><button key={r.id} className={`route-card ${selected===r.id?"active":""}`} onClick={()=>setSelected(r.id)}>
              <div className="route-card-top"><span>{r.recommended ? "RECOMMENDED" : `OPTION ${r.rank}`}</span><b>{r.recommended ? "★" : ""}</b></div><h3>{r.name}</h3><div className="route-metrics"><div><strong>{r.distance_miles}</strong><small>miles</small></div><div><strong>{r.duration_hours}h</strong><small>drive time</small></div></div><div className="risk-bar"><i style={{width:`${Math.min(100, r.average_risk_score/4*100)}%`,background:colors[r.average_risk_score>=3?"severe":r.average_risk_score>=2?"high":r.average_risk_score>=1?"moderate":"low"]}}/></div><small className="risk-caption">Average risk score {r.average_risk_score}/4</small>
            </button>)}</div>
            {active && <><div className="summary-grid">{totals.map((t,i)=><div className="summary-tile" key={i}><small>{t.label}</small><strong>{t.value}</strong></div>)}</div>
            <div className="map-heading"><div><h3>Route map & weather checkpoints</h3><p>Selected route · {active.checkpoints.length} checkpoints · ETA {fmtTime(active.eta)}</p></div><span className="map-legend"><i style={{background:colors.low}}/> Low <i style={{background:colors.moderate}}/> Mod. <i style={{background:colors.high}}/> High <i style={{background:colors.severe}}/> Severe</span></div>
            <div className="map-wrap"><MapView routes={data.routes} selected={selected} forecastHour={forecastHour}/></div>
            <div className="forecast-control"><div><b>Forecast corridor heatmap</b><span>Weather at every checkpoint for the selected hour after departure.</span></div><strong>+{forecastHour}h</strong></div>
            <input className="range" type="range" min="0" max="48" step="1" value={forecastHour} onChange={e=>setForecastHour(Number(e.target.value))}/>
            <div className="range-labels"><span>Departure</span><span>+24 hours</span><span>+48 hours</span></div>
            <div className="checkpoint-table"><div className="table-title">CHECKPOINT CONDITIONS</div><div className="table-scroll"><table><thead><tr><th>Distance</th><th>ETA</th><th>Wind</th><th>Rain</th><th>Snow</th><th>Risk</th></tr></thead><tbody>{active.checkpoints.map((c,i)=><tr key={i}><td>{c.mile.toFixed(1)} mi</td><td>{fmtTime(c.eta)}</td><td>{c.weather?.wind_mph ?? "—"} mph</td><td>{c.weather?.rain_in_hr ?? "—"}</td><td>{c.weather?.snow_in_hr ?? "—"}</td><td><span className="risk-pill" style={{color:colors[c.risk],background:`${colors[c.risk]}18`}}>{label(c.risk)}</span></td></tr>)}</tbody></table></div></div>
            <div className="logic-note"><b>Recommendation logic</b><p>{data.recommendation_basis.join(" → ")}. Routes with unavailable forecast checkpoints are visibly marked; inspect those conditions before dispatch.</p></div>
            </>}
          </>}
        </section>
      </section>
      <footer><span>SPOTTER · ROUTE SAFETY INTELLIGENCE</span><span>Decision support only · Verify conditions before dispatch</span></footer>
    </main>
  </div>;
}
