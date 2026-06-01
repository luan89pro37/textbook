import { useCallback, useEffect, useRef, useState } from "react";
import {
  approveAiPdfChunks,
  approveAiPdfLessons,
  approveAiPdfTopics,
  extractAiPdfChunks,
  extractAiPdfLessons,
  extractAiPdfTopics,
  getAiPdfChunks,
  getAiPdfJob,
  getAiPdfLessons,
  getAiPdfStatus,
  getAiPdfTopics,
  importAiPdfPostgres,
  listAiPdfJobs,
  saveAiPdfChunks,
  saveAiPdfLessons,
  saveAiPdfTopics,
} from "../../shared/api/aiPdfApi.js";
import ErrorState from "../../components/ErrorState.jsx";
import LoadingState from "../../components/LoadingState.jsx";
import AiPdfJobDetailPage from "./AiPdfJobDetailPage.jsx";
import AiPdfUploadPage from "./AiPdfUploadPage.jsx";
import ReviewChunksPage from "./ReviewChunksPage.jsx";
import ReviewLessonsPage from "./ReviewLessonsPage.jsx";
import ReviewTopicsPage from "./ReviewTopicsPage.jsx";

const BUSY = new Set(["extracting_topics", "extracting_lessons", "extracting_chunks", "importing"]);

export default function AiPdfWorkspace() {
  const [jobs, setJobs] = useState([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState("");
  const [jobId, setJobId] = useState("");
  const [job, setJob] = useState(null);
  const [status, setStatus] = useState(null);
  const [step, setStep] = useState("upload");
  const [topics, setTopics] = useState([]);
  const [lessons, setLessons] = useState([]);
  const [chunks, setChunks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [importResult, setImportResult] = useState(null);
  const pollRef = useRef(null);

  const loadJobs = useCallback(async () => {
    setJobsLoading(true);
    setJobsError("");
    try {
      const data = await listAiPdfJobs();
      setJobs(Array.isArray(data) ? data : []);
    } catch (err) {
      setJobsError(err.message);
    } finally {
      setJobsLoading(false);
    }
  }, []);

  const refreshStatus = useCallback(async (id) => {
    if (!id) return;
    const s = await getAiPdfStatus(id);
    setStatus(s);
    const j = await getAiPdfJob(id);
    setJob(j);
    if (s.status === "reviewing_topics" || (s.topic_count > 0 && step === "topics")) {
      const t = await getAiPdfTopics(id);
      setTopics(t.topics);
    }
    if (s.status === "reviewing_lessons" || s.lesson_count > 0) {
      const l = await getAiPdfLessons(id);
      setLessons(l.lessons);
    }
    if (s.status === "reviewing_chunks" || s.chunk_count > 0) {
      const c = await getAiPdfChunks(id);
      setChunks(c.chunks);
    }
  }, [step]);

  function stopPoll() {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }

  function startPoll(id) {
    stopPoll();
    pollRef.current = setInterval(() => {
      refreshStatus(id).catch(() => {});
    }, 2000);
  }

  useEffect(() => {
    loadJobs();
    return stopPoll;
  }, [loadJobs]);

  useEffect(() => {
    if (!jobId) return;
    refreshStatus(jobId).catch(() => {});
    if (status && BUSY.has(status.status)) startPoll(jobId);
    else stopPoll();
  }, [jobId, status?.status]);

  async function runAction(fn, { successMsg } = {}) {
    setLoading(true);
    setError("");
    try {
      await fn();
      if (successMsg) setError("");
      await refreshStatus(jobId);
      if (BUSY.has((await getAiPdfStatus(jobId)).status)) startPoll(jobId);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function updateList(setter, index, field, value) {
    setter((list) => list.map((item, i) => (i === index ? { ...item, [field]: value } : item)));
  }

  function onUploaded(created) {
    const id = created?.job_id;
    setJobId(id);
    setJob(created);
    setStep("topics");
    loadJobs();
    startPoll(id);
  }

  function selectJob(id) {
    setJobId(id);
    setStep("topics");
    setTopics([]);
    setLessons([]);
    setChunks([]);
    setImportResult(null);
    refreshStatus(id);
  }

  return (
    <div className="aiPdfWorkspace">
      <aside className="aiPdfJobSidebar panel">
        <h3>AI PDF Jobs</h3>
        {jobsLoading ? <LoadingState message="Đang tải..." /> : null}
        {jobsError ? <ErrorState message={jobsError} onRetry={loadJobs} /> : null}
        <ul className="jobList compact">
          {jobs.map((j) => (
            <li key={j.job_id}>
              <button type="button" className={jobId === j.job_id ? "active" : ""} onClick={() => selectJob(j.job_id)}>
                <strong>{j.book_name}</strong>
                <span className="mono smallText">{j.status}</span>
              </button>
            </li>
          ))}
        </ul>
        <button type="button" className="secondary-action" onClick={() => { setJobId(""); setStep("upload"); setJob(null); }}>
          + Job mới
        </button>
      </aside>

      <div className="aiPdfMain">
        {!jobId || step === "upload" ? (
          <AiPdfUploadPage onUploaded={onUploaded} />
        ) : (
          <AiPdfJobDetailPage job={job} status={status} activeStep={step} onStepChange={setStep}>
            {step === "topics" ? (
              <ReviewTopicsPage
                jobId={jobId}
                topics={topics}
                loading={loading}
                error={status?.error_message || error}
                onChange={(i, f, v) => updateList(setTopics, i, f, v)}
                onExtract={() => runAction(() => extractAiPdfTopics(jobId), { successMsg: "ok" })}
                onSave={() => runAction(() => saveAiPdfTopics(jobId, topics))}
                onApprove={() => runAction(async () => {
                  await approveAiPdfTopics(jobId, topics);
                  setStep("lessons");
                })}
                onBack={() => setStep("upload")}
                onNext={() => setStep("lessons")}
              />
            ) : null}
            {step === "lessons" ? (
              <ReviewLessonsPage
                lessons={lessons}
                loading={loading}
                error={status?.error_message || error}
                onChange={(i, f, v) => updateList(setLessons, i, f, v)}
                onExtract={() => runAction(() => extractAiPdfLessons(jobId))}
                onSave={() => runAction(() => saveAiPdfLessons(jobId, lessons))}
                onApprove={() => runAction(async () => {
                  await approveAiPdfLessons(jobId, lessons);
                  setStep("chunks");
                })}
                onBack={() => setStep("topics")}
                onNext={() => setStep("chunks")}
              />
            ) : null}
            {step === "chunks" ? (
              <ReviewChunksPage
                chunks={chunks}
                loading={loading}
                error={status?.error_message || error}
                importResult={importResult}
                onChange={(i, f, v) => updateList(setChunks, i, f, v)}
                onExtract={() => runAction(() => extractAiPdfChunks(jobId))}
                onSave={() => runAction(() => saveAiPdfChunks(jobId, chunks))}
                onApprove={() => runAction(() => approveAiPdfChunks(jobId, chunks))}
                onImport={() => runAction(async () => {
                  const r = await importAiPdfPostgres(jobId);
                  setImportResult(r);
                })}
                onBack={() => setStep("lessons")}
              />
            ) : null}
          </AiPdfJobDetailPage>
        )}
      </div>
    </div>
  );
}
