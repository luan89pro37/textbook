import { useEffect, useState } from "react";
import { API_BASE_URL, health } from "./shared/api/aiPdfApi.js";
import ErrorState from "./components/ErrorState.jsx";
import SearchTestView from "./views/SearchTestView.jsx";
import AiPdfWorkspace from "./views/aiPdf/AiPdfWorkspace.jsx";

export default function App() {
  const [workspaceMode, setWorkspaceMode] = useState("ai-pdf");
  const [healthInfo, setHealthInfo] = useState(null);
  const [healthError, setHealthError] = useState("");

  useEffect(() => {
    checkHealth();
  }, []);

  async function checkHealth() {
    try {
      const data = await health();
      setHealthInfo(data);
      setHealthError("");
    } catch (err) {
      setHealthInfo(null);
      setHealthError(err.message || "Không kết nối được backend");
    }
  }

  const backendOk = healthInfo?.status === "ok";

  return (
    <div className="appShell review-shell workspaceShell">
      <aside className="appSidebar">
        <div className="sidebarBrand">
          <span className="brandMark">AI</span>
          <div>
            <h1>AI Tra Cứu</h1>
            <p>Textbook · AI PDF nội bộ</p>
          </div>
        </div>
        <button
          type="button"
          className={`searchModeButton ${workspaceMode === "ai-pdf" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("ai-pdf")}
        >
          AI PDF (nội bộ)
        </button>
        <button
          type="button"
          className={`searchModeButton ${workspaceMode === "search" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("search")}
        >
          Tìm kiếm học liệu
        </button>
        <div className="sidebarFooter">
          <button type="button" className={`healthBadge ${backendOk ? "ok" : "down"}`} onClick={checkHealth}>
            Backend: {backendOk ? "OK" : healthError ? "Không kết nối" : "Đang kiểm tra..."}
          </button>
          <span className="smallText">API {API_BASE_URL}</span>
        </div>
      </aside>

      <main className="appMain">
        <header className="workspaceTopbar">
          <div className="workspaceTitle">
            <h2>{workspaceMode === "search" ? "Search học liệu" : "AI PDF Processing"}</h2>
            <p>
              {workspaceMode === "search"
                ? "Tìm class, subject, topic, lesson, chunk qua PostgreSQL / Neo4j"
                : "Upload PDF, Gemini trích xuất, duyệt và import PostgreSQL — không qua pipeline service"}
            </p>
          </div>
        </header>

        {healthError ? <div className="warningBox inlineNotice">{healthError}</div> : null}
        {workspaceMode === "search" ? <SearchTestView /> : <AiPdfWorkspace />}
      </main>
    </div>
  );
}
