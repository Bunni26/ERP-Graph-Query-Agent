import { useEffect, useRef, useState } from "react";

import { clearSession, sendNLQuery } from "../api/client";


const styles = {
  container: {
    height: "100vh",
    display: "flex",
    flexDirection: "column",
    borderRight: "1px solid #e0e0e0",
    width: 380,
    background: "#fff",
  },
  header: {
    position: "relative",
    padding: 16,
    background: "#1a1a2e",
    color: "#fff",
  },
  title: {
    margin: 0,
    fontSize: 18,
    fontWeight: 700,
  },
  subtitle: {
    marginTop: 6,
    fontSize: 12,
    opacity: 0.85,
  },
  clearButton: {
    position: "absolute",
    right: 16,
    top: 16,
    border: "1px solid rgba(255, 255, 255, 0.35)",
    background: "transparent",
    color: "#fff",
    borderRadius: 8,
    padding: "4px 10px",
    fontSize: 12,
    cursor: "pointer",
  },
  messagesArea: {
    flex: 1,
    overflowY: "auto",
    padding: 12,
    background: "#f8f9fa",
    display: "flex",
    flexDirection: "column",
    gap: 10,
  },
  row: {
    display: "flex",
    width: "100%",
  },
  userRow: {
    justifyContent: "flex-end",
  },
  assistantRow: {
    justifyContent: "flex-start",
  },
  bubbleBase: {
    maxWidth: "86%",
    padding: "10px 12px",
    fontSize: 14,
    lineHeight: 1.4,
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
  },
  userBubble: {
    background: "#1a1a2e",
    color: "#fff",
    borderRadius: "12px 12px 0 12px",
  },
  assistantBubble: {
    background: "#fff",
    border: "1px solid #e0e0e0",
    borderRadius: "12px 12px 12px 0",
    color: "#1a1a1a",
  },
  metaRow: {
    display: "flex",
    gap: 6,
    alignItems: "center",
    marginTop: 8,
  },
  agentTag: {
    fontSize: 11,
    fontWeight: 700,
    color: "#1e3a8a",
    marginBottom: 6,
  },
  insightsList: {
    marginTop: 8,
    marginBottom: 0,
    paddingLeft: 18,
    fontSize: 12,
    color: "#1f2937",
  },
  sourceTag: {
    fontSize: 11,
    color: "#5f6368",
    background: "#f1f3f4",
    borderRadius: 999,
    padding: "2px 8px",
    textTransform: "uppercase",
  },
  confidenceTag: {
    fontSize: 11,
    borderRadius: 999,
    padding: "2px 8px",
    fontWeight: 600,
  },
  queryToggle: {
    marginTop: 8,
    background: "transparent",
    border: "1px solid #d8dce0",
    borderRadius: 6,
    fontSize: 11,
    padding: "3px 8px",
    cursor: "pointer",
    color: "#374151",
  },
  preBlock: {
    marginTop: 8,
    background: "#f1f3f4",
    borderRadius: 8,
    padding: 8,
    fontSize: 11,
    lineHeight: 1.45,
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
    overflowX: "auto",
    whiteSpace: "pre-wrap",
  },
  loading: {
    fontSize: 13,
    color: "#6b7280",
    padding: "0 6px",
  },
  inputArea: {
    padding: 12,
    borderTop: "1px solid #e0e0e0",
    display: "flex",
    gap: 10,
    alignItems: "flex-end",
    background: "#fff",
  },
  textarea: {
    flex: 1,
    resize: "none",
    borderRadius: 8,
    border: "1px solid #d1d5db",
    padding: "8px 10px",
    fontSize: 14,
    outline: "none",
    fontFamily: "inherit",
  },
  sendButton: {
    background: "#1a1a2e",
    color: "#fff",
    border: "none",
    borderRadius: 8,
    padding: "10px 14px",
    fontSize: 14,
    cursor: "pointer",
    minWidth: 70,
  },
  sendButtonDisabled: {
    opacity: 0.6,
    cursor: "not-allowed",
  },
};


const getConfidenceStyle = (confidence) => {
  if (confidence >= 0.85) {
    return { background: "#dcfce7", color: "#166534" };
  }
  if (confidence >= 0.7) {
    return { background: "#fef3c7", color: "#92400e" };
  }
  return { background: "#fee2e2", color: "#991b1b" };
};


const AssistantMessage = ({ message }) => {
  const [isQueryOpen, setIsQueryOpen] = useState(false);
  const [isWhyOpen, setIsWhyOpen] = useState(false);

  return (
    <div style={{ ...styles.row, ...styles.assistantRow }}>
      <div style={{ ...styles.bubbleBase, ...styles.assistantBubble }}>
        <div style={styles.agentTag}>Dodge AI · Graph Agent</div>
        <div>{message.text}</div>

        {message.insights?.length ? (
          <ul style={styles.insightsList}>
            {message.insights.slice(0, 4).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        ) : null}

        {message.cypher ? (
          <>
            <button
              type="button"
              style={styles.queryToggle}
              onClick={() => setIsQueryOpen((open) => !open)}
            >
              {isQueryOpen ? "▲ Query" : "▼ Query"}
            </button>
            {isQueryOpen ? <pre style={styles.preBlock}>{message.cypher}</pre> : null}
          </>
        ) : null}

        {message.explanation ? (
          <>
            <button
              type="button"
              style={styles.queryToggle}
              onClick={() => setIsWhyOpen((open) => !open)}
            >
              {isWhyOpen ? "▲ Why this answer" : "▼ Why this answer"}
            </button>
            {isWhyOpen ? <pre style={styles.preBlock}>{message.explanation}</pre> : null}
          </>
        ) : null}

        <div style={styles.metaRow}>
          {message.confidence > 0 ? (
            <span
              style={{
                ...styles.confidenceTag,
                ...getConfidenceStyle(message.confidence),
              }}
            >
              {`Confidence ${(message.confidence * 100).toFixed(0)}%`}
            </span>
          ) : null}
          {message.source ? <span style={styles.sourceTag}>{message.source}</span> : null}
        </div>
      </div>
    </div>
  );
};


const UserMessage = ({ message }) => (
  <div style={{ ...styles.row, ...styles.userRow }}>
    <div style={{ ...styles.bubbleBase, ...styles.userBubble }}>{message.text}</div>
  </div>
);


const makeMessage = (role, text, extras = {}) => ({
  id: crypto.randomUUID(),
  role,
  text,
  cypher: extras.cypher || null,
  confidence: extras.confidence || 0,
  source: extras.source || "",
  explanation: extras.explanation || "",
  insights: extras.insights || [],
});

const DEFAULT_WELCOME_MESSAGE =
  "Dodge AI (Graph Agent)\nHi! I can help you analyze the Order to Cash process.";


export default function ChatPanel({ onQueryResult }) {
  const [messages, setMessages] = useState(() => [
    makeMessage("assistant", DEFAULT_WELCOME_MESSAGE),
  ]);
  const [inputValue, setInputValue] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [sessionId] = useState(() => crypto.randomUUID());
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isLoading]);

  const resetConversation = async () => {
    try {
      await clearSession(sessionId);
    } finally {
      setMessages([makeMessage("assistant", DEFAULT_WELCOME_MESSAGE)]);
    }
  };

  const handleSubmit = async () => {
    const trimmed = inputValue.trim();
    if (!trimmed || isLoading) {
      return;
    }

    const userMessage = makeMessage("user", trimmed);
    setMessages((prev) => [...prev, userMessage]);
    setIsLoading(true);

    try {
      const result = await sendNLQuery(trimmed, sessionId);
      const assistantMessage = makeMessage("assistant", result.response || "", {
        cypher: result.cypher,
        confidence: result.confidence,
        source: result.source,
        explanation: result.explanation,
        insights: result.insights,
      });
      setMessages((prev) => [...prev, assistantMessage]);
      onQueryResult?.(result);
    } catch (_error) {
      const errorMessage = makeMessage(
        "assistant",
        "I couldn't complete that request right now. Please try again.",
      );
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsLoading(false);
      setInputValue("");
    }
  };

  const onInputKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  };

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <h2 style={styles.title}>Dodge AI</h2>
        <div style={styles.subtitle}>Graph Agent</div>
        <button type="button" style={styles.clearButton} onClick={() => void resetConversation()}>
          Clear
        </button>
      </div>

      <div style={styles.messagesArea}>
        {messages.map((message) =>
          message.role === "assistant" ? (
            <AssistantMessage key={message.id} message={message} />
          ) : (
            <UserMessage key={message.id} message={message} />
          ),
        )}
        {isLoading ? <div style={styles.loading}>...</div> : null}
        <div ref={messagesEndRef} />
      </div>

      <div style={styles.inputArea}>
        <textarea
          rows={2}
          value={inputValue}
          onChange={(event) => setInputValue(event.target.value)}
          onKeyDown={onInputKeyDown}
          placeholder="Analyze anything"
          style={styles.textarea}
          disabled={isLoading}
        />
        <button
          type="button"
          onClick={() => void handleSubmit()}
          disabled={isLoading || !inputValue.trim()}
          style={{
            ...styles.sendButton,
            ...(isLoading || !inputValue.trim() ? styles.sendButtonDisabled : {}),
          }}
        >
          Send
        </button>
      </div>
    </div>
  );
}
