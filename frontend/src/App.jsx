import { useState } from "react";

function App() {
  const [image, setImage] = useState(null);

  const handleImageUpload = (event) => {
    const file = event.target.files[0];

    if (file) {
      setImage(URL.createObjectURL(file));
    }
  };

  return (
    <div className="min-h-screen bg-slate-900 text-slate-800">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-8 py-5">
        <h1 className="text-2xl font-bold text-blue-700">CrowdSense</h1>
        <p className="text-sm text-slate-500">
          AI-Powered Crowd Monitoring System
        </p>
      </header>

      {/* Main Content */}
      <main className="max-w-5xl mx-auto px-6 py-12">
        <div className="mb-8">
          <h2 className="text-3xl font-bold text-slate-100">Crowd Analysis</h2>
          <p className="text-slate-500 mt-2">
            Upload a crowd image to analyze zone-wise density and Level of
            Service.
          </p>
        </div>

        {/* Upload Section */}
        <div className="bg-white border border-e-black rounded-xl px-8 pt-4 pb-8 shadow-sm">
          <h3 className="text-lg font-semibold mb-2">Upload Crowd Image</h3>

          <label className="flex flex-col items-center justify-center border-2 border-dashed border-black-300 rounded-xl p-1 cursor-pointer hover:bg-blue-50 transition">
            <span className="text-blue-600 text-4xl mb-3">↑</span>

            <span className="font-semibold text-slate-700">
              Click to upload an image
            </span>

            <span className="text-sm text-slate-400 mt-1">
              PNG, JPG or JPEG
            </span>

            <input
              type="file"
              accept="image/png, image/jpeg"
              onChange={handleImageUpload}
              className="hidden"
            />
          </label>

          {/* Image Preview */}
          {image && (
            <div className="mt-5 ">
              <h3 className="font-semibold mb-3">Image Preview</h3>

              <img 
                src={image}
                alt="Uploaded crowd"
                className=" max-h-20  object-contain  border mx-auto cursor-pointer"
              />

              <p className="text-sm text-green-600 mt-3">
                Image uploaded successfully.
              </p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
