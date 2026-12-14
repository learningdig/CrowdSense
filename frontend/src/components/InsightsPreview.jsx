const zones = [
  { name: 'North Gate', value: 82, level: 'High', tone: 'high' },
  { name: 'Central Plaza', value: 61, level: 'Moderate', tone: 'medium' },
  { name: 'East Walkway', value: 38, level: 'Low', tone: 'low' },
  { name: 'South Exit', value: 49, level: 'Moderate', tone: 'medium' },
]

export default function InsightsPreview() {
  return (
    <section className="insights-section">
      <div className="insights-inner">
        <div className="insights-copy"><span className="eyebrow">THE OPERATOR VIEW</span><h2>Understand the<br /><em>whole picture.</em></h2><p>Bring zone conditions, risk signals and movement guidance into one clear operational view.</p><a href="#about" className="text-link">How CrowdSense works <span>→</span></a><span className="preview-disclaimer">Illustrative dashboard preview · Sample values, not live analysis</span></div>
        <div className="mock-dashboard">
          <div className="mock-header"><div><span className="mock-logo">C</span><b>Venue overview</b></div><span className="mock-date">DEMO SCENARIO · 14:30</span></div>
          <div className="mock-stats"><div><small>MONITORED ZONES</small><b>04</b><span>Venue sectors</span></div><div><small>RISK SIGNAL</small><b className="stat-amber">Moderate</b><span>Illustrative status</span></div><div><small>ROUTE OPTIONS</small><b>03</b><span>Sample alternatives</span></div></div>
          <div className="mock-content"><div className="zone-panel"><div className="mock-panel-title"><b>Zone density overview</b><span>DEMO DATA</span></div>{zones.map((zone) => <div className="zone-row" key={zone.name}><div className="zone-label"><span>{zone.name}</span><b className={`risk-${zone.tone}`}>{zone.level}</b></div><div className="bar-track"><i className={`bar-${zone.tone}`} style={{ width: `${zone.value}%` }} /></div></div>)}</div>
            <div className="route-panel"><div className="mock-panel-title"><b>Movement guidance</b><span>PREVIEW</span></div><div className="route-visual"><div className="route-line route-a"/><div className="route-line route-b"/><span className="route-node node-a">A</span><span className="route-node node-b">B</span><span className="route-node node-c">C</span><span className="route-node node-d">D</span></div><div className="route-legend"><span><i className="legend-safe"/> Suggested path</span><span><i className="legend-busy"/> Congested area</span></div></div></div>
          <div className="mock-footer"><span><i className="status-dot"/> EXAMPLE OUTPUT</span><span>Human review before action</span></div>
        </div>
      </div>
    </section>
  )
}
