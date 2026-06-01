export default function ReviewChunksPage({
  chunks,
  loading,
  error,
  importResult,
  onChange,
  onExtract,
  onSave,
  onApprove,
  onImport,
  onBack,
}) {
  const list = Array.isArray(chunks) ? chunks : [];

  return (
    <section className="panel">
      <div className="panelHeader">
        <h2>Review Chunks</h2>
        <p className="muted">{list.length} chunk · sau khi duyệt có thể import vào PostgreSQL</p>
      </div>
      {error ? <div className="inlineError">{error}</div> : null}
      {importResult ? (
        <div className="successBox">
          Đã import: topic {importResult.imported?.topic}, lesson {importResult.imported?.lesson}, chunk {importResult.imported?.chunk}
        </div>
      ) : null}
      <div className="review-toolbar">
        <button type="button" className="secondary-action" onClick={onExtract} disabled={loading}>Trích xuất chunk</button>
        <button type="button" className="secondary-action" onClick={onSave} disabled={loading}>Lưu</button>
        <button type="button" className="primaryButton" onClick={onApprove} disabled={loading}>Duyệt chunk</button>
        <button type="button" className="primaryButton" onClick={onImport} disabled={loading}>Import PostgreSQL</button>
      </div>
      <div className="dataTableWrap">
        <table className="dataTable">
          <thead>
            <tr>
              <th>Lesson</th>
              <th>Chunk</th>
              <th>Tên</th>
              <th>Start</th>
              <th>End</th>
            </tr>
          </thead>
          <tbody>
            {list.map((row, i) => (
              <tr key={row.chunk_id || row.id || i}>
                <td><input type="number" className="tableInput" value={row.lesson_num} onChange={(e) => onChange(i, "lesson_num", Number(e.target.value))} /></td>
                <td><input type="number" className="tableInput" value={row.chunk_num} onChange={(e) => onChange(i, "chunk_num", Number(e.target.value))} /></td>
                <td><input className="tableInput" value={row.chunk_name || ""} onChange={(e) => onChange(i, "chunk_name", e.target.value)} /></td>
                <td><input type="number" className="tableInput" value={row.start ?? ""} onChange={(e) => onChange(i, "start", Number(e.target.value))} /></td>
                <td><input type="number" className="tableInput" value={row.end ?? ""} onChange={(e) => onChange(i, "end", Number(e.target.value))} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="stepActions">
        <button type="button" onClick={onBack}>Bài học</button>
      </div>
    </section>
  );
}
