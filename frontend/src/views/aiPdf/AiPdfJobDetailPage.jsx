import JobStatusBadge from "../../components/JobStatusBadge.jsx";

const STEPS = [
  { id: "upload", label: "Upload" },
  { id: "topics", label: "Topics" },
  { id: "lessons", label: "Lessons" },
  { id: "chunks", label: "Chunks" },
];

export default function AiPdfJobDetailPage({ job, status, activeStep, onStepChange, children }) {
  return (
    <div className="jobDetailLayout">
      <section className="panel inspectorCard">
        <h3>AI PDF Job Detail</h3>
        <dl className="statusGrid">
          <dt>Job ID</dt>
          <dd className="mono breakText">{job?.job_id || "-"}</dd>
          <dt>Sách</dt>
          <dd>{job?.book_name || "-"}</dd>
          <dt>Khối / Môn</dt>
          <dd>{job?.class_name} · {job?.subject_name}</dd>
          <dt>Trạng thái</dt>
          <dd>{status?.status || job?.status ? <JobStatusBadge status={status?.status || job?.status} /> : "-"}</dd>
          <dt>Topics / Lessons / Chunks</dt>
          <dd>{job?.topic_count ?? 0} / {job?.lesson_count ?? 0} / {job?.chunk_count ?? 0}</dd>
        </dl>
        <nav className="reviewStepper inline">
          {STEPS.map((s) => (
            <button
              key={s.id}
              type="button"
              className={activeStep === s.id ? "active" : ""}
              onClick={() => onStepChange(s.id)}
            >
              {s.label}
            </button>
          ))}
        </nav>
        {status?.message ? <p className="muted smallText">{status.message}</p> : null}
        {status?.error_message ? <div className="inlineError">{status.error_message}</div> : null}
      </section>
      {children}
    </div>
  );
}
