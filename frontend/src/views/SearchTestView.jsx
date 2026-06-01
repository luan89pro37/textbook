import { useMemo, useState } from "react";
import { searchEntities } from "../shared/api/searchApi.js";
import { getPdfUrl } from "../shared/api/aiPdfApi.js";

function groupByType(items) {
  const groups = {
    class: [],
    subject: [],
    topic: [],
    lesson: [],
    chunk: [],
    keyword: [],
  };
  for (const item of items || []) {
    const type = item?.type;
    if (type && groups[type]) groups[type].push(item);
  }
  return groups;
}

function ResultList({ title, items }) {
  if (!items?.length) return null;
  return (
    <section className="searchResultSection">
      <h3>{title}</h3>
      <div className="searchResultList">
        {items.map((item) => (
          <article className="searchResultItem" key={`${title}-${item.id}`}>
            <div>
              <strong>{item.name || "Không có tên"}</strong>
              <span>
                {[item.parent_name, item.type, item.source].filter(Boolean).join(" · ")}
              </span>
            </div>
            {getPdfUrl(item) ? (
              <a href={getPdfUrl(item)} target="_blank" rel="noreferrer">
                Mở tài liệu
              </a>
            ) : null}
          </article>
        ))}
      </div>
    </section>
  );
}

export default function SearchTestView() {
  const [query, setQuery] = useState("pháp luật");
  const [category, setCategory] = useState("all");
  const [size, setSize] = useState(20);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const grouped = useMemo(() => groupByType(result?.items), [result]);

  async function onSubmit(event) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError("");
    try {
      setResult(
        await searchEntities({
          query: query.trim(),
          category: category === "all" ? "all" : category,
          size,
        }),
      );
    } catch (err) {
      setError(err.message || "Không search được.");
      setResult(null);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="searchTestPage">
      <form className="searchBox" onSubmit={onSubmit}>
        <div className="searchBoxHeader">
          <div>
            <span className="brandEyebrow">Search test</span>
            <h2>Tìm học liệu trong textbook</h2>
            <p>Dùng API nội bộ <code>/api/search</code> (PostgreSQL + Neo4j).</p>
          </div>
          <button type="submit" className="primaryButton" disabled={loading || !query.trim()}>
            {loading ? "Đang tìm..." : "Tìm kiếm"}
          </button>
        </div>

        <div className="searchControls">
          <label>
            <span>Từ khóa</span>
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ví dụ: mạng LAN" />
          </label>
          <label>
            <span>Loại</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="all">Tất cả</option>
              <option value="class">Lớp</option>
              <option value="subject">Môn</option>
              <option value="topic">Chủ đề</option>
              <option value="lesson">Bài học</option>
              <option value="chunk">Chunk</option>
              <option value="keyword">Keyword</option>
            </select>
          </label>
          <label>
            <span>Số kết quả</span>
            <input type="number" min="1" max="100" value={size} onChange={(event) => setSize(Number(event.target.value) || 20)} />
          </label>
        </div>
      </form>

      {error ? <div className="warningBox inlineNotice">{error}</div> : null}

      {result ? (
        <div className="searchSummaryGrid">
          <div className="searchMetric">
            <span>Tổng</span>
            <strong>{result.total ?? result.items?.length ?? 0}</strong>
          </div>
          <div className="searchMetric">
            <span>Trang</span>
            <strong>{result.page ?? 1}</strong>
          </div>
        </div>
      ) : null}

      <div className="searchResults">
        <ResultList title="Lớp" items={grouped.class} />
        <ResultList title="Môn học" items={grouped.subject} />
        <ResultList title="Chủ đề" items={grouped.topic} />
        <ResultList title="Bài học" items={grouped.lesson} />
        <ResultList title="Chunk" items={grouped.chunk} />
        <ResultList title="Keyword" items={grouped.keyword} />
        {result && !result.items?.length ? <div className="emptySearchResult">Không có kết quả.</div> : null}
      </div>
    </section>
  );
}
