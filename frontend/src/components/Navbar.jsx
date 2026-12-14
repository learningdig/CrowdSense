import { useState } from "react";

const links = [
  ["Home", "#home"],
  ["Analyze", "#analyze"],
  ["Capabilities", "#capabilities"],
  ["About", "#about"],
];

export default function Navbar() {
  const [darkMode, setDarkMode] = useState(
    document.documentElement.classList.contains("dark"),
  );


  return (
    <header className="site-header">
      <a className="brand" href="#home" aria-label="CrowdSense home">
        <span className="brand-mark">
          <span>◈</span>
        </span>
        <span className="brand-copy">
          <strong>CrowdSense</strong>
          <small>Know the crowd before it builds</small>
        </span>
      </a>

      <nav className="main-nav" aria-label="Main navigation">
        {links.map(([label, href], index) => (
          <a className={index === 0 ? "active" : ""} href={href} key={label}>
            {label}
          </a>
        ))}
      </nav>

      <a href="/signin.html" target="_blank" rel="noopener noreferrer">
        Sign in →
      </a>
    </header>
  );
}
