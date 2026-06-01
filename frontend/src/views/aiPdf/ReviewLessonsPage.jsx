export default function ReviewLessonsPage({
  lessons,
  loading,
  error,
  onChange,
  onExtract,
  onSave,
  onApprove,
  onNext,
  onBack,
}) {
  const list = Array.isArray(lessons) ? lessons : [];

  return (
    <section className="panel">
      <div className="panelHeader">
        <h2>Review Lessons</h2>
        <p className="muted">{list.length} bài học</p>
      </div>
      {error ? <div className="inlineError">{error}</div> : null}
      <div className="review-toolbar">
        <button type="button" className="secondary-action" onClick={onExtract} disabled={loading}>Trích xuất bài học</button>
        <button type="button" className="secondary-action" onClick={onSave} disabled={loading}>Lưu</button>
        <button type="button" className="primaryButton" onClick={onApprove} disabled={loading}>Duyệt bài học</button>
      </div>
      {list.length === 0 ? <p className="muted">Chưa có bài học. Cần duyệt chủ đề trước, rồi trích xuất.</p> : null}
      <div className="dataTableWrap">
        <table className="dataTable">
          <thead>
            <tr>
              <th>Topic</th>
              <th>Lesson</th>
              <th>Tên bài</th>
              <th>Loại</th>
            </tr>
          </thead>
          <tbody>
            {list.map((row, i) => (
              <tr key={`${row.topic_num}-${row.lesson_num}-${i}`}>
                <td><input type="number" className="tableInput" value={row.topic_num} onChange={(e) => onChange(i, "topic_num", Number(e.target.value))} /></td>
                <td><input type="number" className="tableInput" value={row.lesson_num} onChange={(e) => onChange(i, "lesson_num", Number(e.target.value))} /></td>
                <td><input className="tableInput" value={row.lesson_name || ""} onChange={(e) => onChange(i, "lesson_name", e.target.value)} /></td>
                <td><input className="tableInput" value={row.lesson_type || ""} onChange={(e) => onChange(i, "lesson_type", e.target.value)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="stepActions">
        <button type="button" onClick={onBack}>Chủ đề</button>
        <button type="button" className="primaryButton" onClick={onNext}>Tiếp: chunk</button>
      </div>
    </section>
  );
}
