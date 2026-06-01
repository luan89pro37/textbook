import { useState } from "react";
import { createAiPdfJob } from "../../shared/api/aiPdfApi.js";

export default function AiPdfUploadPage({ onUploaded }) {
  const [file, setFile] = useState(null);
  const [form, setForm] = useState({
    book_name: "",
    class_name: "11",
    subject_name: "Tin học",
    subject_type: "schoolbook",
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  function update(name, value) {
    setForm((c) => ({ ...c, [name]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    if (!file) {
      setError("Vui lòng chọn file PDF.");
      return;
    }
    const body = new FormData();
    body.append("file", file);
    body.append("book_name", form.book_name.trim() || file.name.replace(/\.pdf$/i, ""));
    body.append("class_name", form.class_name);
    body.append("subject_name", form.subject_name);
    body.append("subject_type", form.subject_type);
    setLoading(true);
    try {
      const created = await createAiPdfJob(body);
      onUploaded?.(created);
    } catch (err) {
      setError(err.message || "Upload thất bại.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel uploadCard">
      <div className="panelHeader">
        <div>
          <h2>AI PDF Upload</h2>
          <p className="muted">Tải sách PDF — xử lý nội bộ qua Gemini (không dùng pipeline service).</p>
        </div>
      </div>
      <form className="formGrid" onSubmit={submit}>
        <label className="fileDrop">
          <strong>{file ? file.name : "Chọn file PDF"}</strong>
          <input className="nativeFileInput" type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </label>
        <label>
          <span>Tên sách</span>
          <input value={form.book_name} onChange={(e) => update("book_name", e.target.value)} placeholder="Tự điền từ tên file" />
        </label>
        <div className="twoColumn">
          <label>
            <span>Khối lớp</span>
            <input required value={form.class_name} onChange={(e) => update("class_name", e.target.value)} />
          </label>
          <label>
            <span>Môn học</span>
            <input required value={form.subject_name} onChange={(e) => update("subject_name", e.target.value)} />
          </label>
        </div>
        <label>
          <span>Loại / bộ sách</span>
          <input value={form.subject_type} onChange={(e) => update("subject_type", e.target.value)} />
        </label>
        {error ? <div className="inlineError">{error}</div> : null}
        <button className="primaryButton primary-action" type="submit" disabled={loading}>
          {loading ? "Đang tải lên..." : "Tạo AI PDF job"}
        </button>
      </form>
    </section>
  );
}
