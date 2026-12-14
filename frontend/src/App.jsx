import { useState } from 'react'
import Navbar from './components/Navbar'
import Hero from './components/Hero'
import UploadPanel from './components/UploadPanel'
import FeatureGrid from './components/FeatureGrid'
import InsightsPreview from './components/InsightsPreview'
import AboutSection from './components/AboutSection'
import Footer from './components/Footer'

export default function App() {
  const [image, setImage] = useState(null)
  const [fileName, setFileName] = useState('')

  const handleImage = (file) => {
    if (!file || !file.type.startsWith('image/')) return
    setImage(URL.createObjectURL(file))
    setFileName(file.name)
  }

  return (
    <div className="app-shell">
      <Navbar />
      <main>
        <Hero />
        <section className="section workspace-section" id="analyze">
          <div className="section-heading">
            <div>
              <span className="eyebrow">OPERATOR WORKSPACE</span>
              <h2>See the crowd. Understand the risk.</h2>
              <p>Start with a venue image and explore the CrowdSense analysis workflow.</p>
            </div>
            <span className="demo-pill"><i /> Presentation preview</span>
          </div>
          <UploadPanel image={image} fileName={fileName} onImage={handleImage} />
        </section>
        <FeatureGrid />
        <InsightsPreview />
        <AboutSection />
      </main>
      <Footer />
    </div>
  )
}
