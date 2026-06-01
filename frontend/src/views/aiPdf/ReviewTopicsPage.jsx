import { useMemo, useState } from "react";
import { getAiPdfSourcePreviewUrl, getAiPdfTopicPreviewUrl } from "../../shared/api/aiPdfApi.js";

export default function ReviewTopicsPage({
  jobId,
  topics,
  loading,
  error,
  onChange,
  onExtract,
  onSave,
  onApprove,
  onNext,
  onBack,
}) {
  const list = Array.isArray(topics) ? topics : [];
  const [index, setIndex] = useState(0);
  const selected = list[Math.min(index, Math.max(list.length - 1, 0))];
  const previewUrl = useMemo(() => {
    if (!jobId || !selected?.topic_num) return "";
    return getAiPdfTopicPreviewUrl(jobId, selected.topic_num);
  }, [jobId, selected?.topic_num]);

  return (
    <section className="panel">
      <div className="panelHeader">
        <h2>Review Topics</h2>
        <p className="muted">{list.length} chủ đề · Gemini nội bộ</p>
      </div>
      {error ? <div className="inlineError">{error}</div> : null}
      {list.length === 0 ? (
        <div className="topicOnboarding">
          <p>Chưa có chủ đề. Trích xuất bằng Gemini trước khi duyệt.</p>
          <button type="button" className="primaryButton" onClick={onExtract} disabled={loading}>Trích xuất chủ đề</button>
        </div>
      ) : (
        <>
          <div className="review-toolbar">
            <button type="button" className="secondary-action" onClick={onExtract} disabled={loading}>Trích xuất lại</button>
            <button type="button" className="secondary-action" onClick={onSave} disabled={loading}>Lưu chỉnh sửa</button>
            <button type="button" className="primaryButton" onClick={onApprove} disabled={loading}>Duyệt tất cả chủ đề</button>
          </div>
          <div className="twoColumn reviewSplit">
            <nav className="review-navigator">
              {list.map((t, i) => (
                <button key={t.topic_num} type="button" className={i === index ? "active" : ""} onClick={() => setIndex(i)}>
                  {String(t.topic_num).padStart(2, "0")} — {t.topic_name}
                </button>
              ))}
            </nav>
            <div className="reviewEditor">
              {selected ? (
                <div className="formGrid">
                  <label><span>Số chủ đề</span><input type="number" value={selected.topic_num} onChange={(e) => onChange(index, "topic_num", Number(e.target.value))} /></label>
                  <label><span>Tên</span><input value={selected.topic_name || ""} onChange={(e) => onChange(index, "topic_name", e.target.value)} /></label>
                  <label><span>Trang bắt đầu</span><input type="number" value={selected.start ?? ""} onChange={(e) => onChange(index, "start", Number(e.target.value))} /></label>
                  <label><span>Trang kết thúc</span><input type="number" value={selected.end ?? ""} onChange={(e) => onChange(index, "end", Number(e.target.value))} /></label>
                </div>
              ) : null}
              {previewUrl ? <iframe title="Topic preview" className="pdfPreviewFrame" src={previewUrl} /> : null}
            </div>
          </div>
        </>
      )}
      <div className="stepActions">
        <button type="button" onClick={onBack}>Quay lại</button>
        <a href={jobId ? getAiPdfSourcePreviewUrl(jobId) : "#"} target="_blank" rel="noreferrer">Sách gốc</a>
        <button type="button" className="primaryButton" onClick={onNext} disabled={list.length === 0}>Tiếp: bài học</button>
      </div>
    </section>
  );
}
