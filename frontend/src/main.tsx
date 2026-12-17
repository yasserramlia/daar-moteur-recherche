import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import About from "./pages/About";
import Book from "./pages/Book";
import Home from "./pages/Home";
import Results from "./pages/Results";
import "./styles.css";

function App() {
  return (
    <>
      <a href="#main" className="skip">Aller au contenu</a>
      <header className="top">
        <Link to="/" className="brand">
          <img src="/favicon.svg" alt="" width={28} height={28} />
          Bibliothèque DAAR
        </Link>
        <nav>
          <NavLink to="/" end>Recherche</NavLink>
          <NavLink to="/about">Comment ça marche</NavLink>
        </nav>
      </header>
      <main id="main">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/search" element={<Results />} />
          <Route path="/book/:id" element={<Book />} />
          <Route path="/about" element={<About />} />
          <Route path="*" element={<p className="notice">Cette page n'existe pas. <Link to="/">Revenir à la recherche</Link></p>} />
        </Routes>
      </main>
      <footer className="foot">
        Textes du domaine public issus de <a href="https://www.gutenberg.org">Project Gutenberg</a>. Projet DAAR,
        Sorbonne Université, 2026.
      </footer>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
