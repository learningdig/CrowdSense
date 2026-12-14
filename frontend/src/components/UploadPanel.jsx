import { useRef, useState } from 'react'

export default function UploadPanel({ image, fileName, onImage }) {
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)
  const chooseFile = (event) => onImage(event.target.files?.[0])
  const onDrop = (event) => { event.preventDefault(); setDragging(false); onImage(event.dataTransfer.files?.[0]) }

  return (
    <div className="upload-layout ">
      <div className="upload-card  ">
        <div className="card-topline "><div><span className="step-number">01</span><div><h3>Upload a venue image</h3><p>Choose a crowd image to begin the analysis workflow.</p></div></div><span className="file-type">JPG · PNG</span></div>
        <div className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={onDrop}>
          {image ? <div className="preview-wrap"><img src={image} alt="Selected crowd preview" /><div className="preview-caption"><span className="success-dot" /> Image selected · {fileName}</div></div> : <><div className="upload-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M4 15.5v3A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-3" /></svg></div><h4>Drop your image here</h4><p>or browse files from your device</p></>}
          <input ref={inputRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={chooseFile} hidden />
          <button className="button button-primary upload-button" onClick={() => inputRef.current?.click()}>{image ? 'Choose another image' : 'Browse image'} <span>↑</span></button>
        </div>
        <div className="upload-note"><span>ⓘ</span> This preview currently selects an image locally. Backend analysis is not connected in this presentation build.</div>
      </div>
      <aside className="workflow-card">
        <span className="eyebrow">WHAT HAPPENS NEXT</span><h3>From image to<br />actionable insight.</h3>
        <div className="workflow-list">
          {[
            ['01', 'Detect people', 'Identify people in the scene'],
            ['02', 'Measure zone density', 'Understand where crowds gather'],
            ['03', 'Assess & guide', 'Review risk and route suggestions'],
          ].map(([n, title, desc]) => <div className="workflow-item" key={n}><span className="workflow-num">{n}</span><div><b>{title}</b><small>{desc}</small></div><span className="workflow-arrow">↗</span></div>)}
        </div>
        <div className="workflow-footer"><span className="pulse-dot" /> ANALYSIS PIPELINE OVERVIEW</div>
      </aside>
    </div>
  )
}
