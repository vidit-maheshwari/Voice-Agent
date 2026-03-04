# 🏠 VoiceEstate — Talk-Back Assistant (POC)

### **Amatyaa SDE Intern Take-Home Assignment Submission**

**VoiceEstate** is a voice-first real estate listing platform designed for agents on the move. It converts spoken commands like *"Create listing DLF Midtown 7 crore 4 BHK vacant"* into structured database operations with real-time, bidirectional voice feedback.

---

## 🏗️ 1. Backend Architecture

The backend is built with **FastAPI** using an asynchronous pipeline for processing audio without blocking the client.

### **The Request Lifecycle (High-Level)**

```mermaid
sequenceDiagram
    participant User
    participant Browser
    participant Backend
    participant GroqCloud
    participant MongoDB

    User->>Browser: "Create listing Sunset Villa..."
    Browser->>Backend: POST /audio/process/{session_id} (Audio Blob)
    Backend-->>Browser: 202 Accepted (Processing...)
    
    rect rgb(240, 240, 240)
        Note over Backend, GroqCloud: Async Pipeline (Background Task)
        Backend->>GroqCloud: Whisper v3 (STT)
        GroqCloud-->>Backend: "Create listing Sunset Villa..."
        Backend->>GroqCloud: Llama 3.1 (Structured Parsing)
        GroqCloud-->>Backend: { "operation": "CREATE", "data": {...} }
    end

    Backend->>MongoDB: Check Existence & Insert
    MongoDB-->>Backend: Success (ID: L005)
    
    Backend->>Browser: [WS] { "type": "talkback", "message": "Successfully created..." }
    Backend->>Browser: [WS] { "type": "listings_update", "listings": [...] }
    Browser->>User: Audio Feedback (TTS) + Real-time UI Update
```

### **Core Design Decisions**
- **Sequential Listing IDs (Entity Disambiguation):** Every listing is assigned a short, human-friendly ID (e.g., `L001`, `L102`). This solves the "trust problem" by allowing agents to say *"Update L101 price to 8 crore"* instead of repeating complex property names that STT might mishear.
- **WebSocket Event Stream:** A persistent WebSocket (`/audio/ws/{session_id}`) is used to push pipeline status updates, live transcripts, and the final talk-back message precisely when they are ready.
- **In-Memory Session State:** Stores "Pending Operations" (e.g., when a name conflict occurs).
    - *Trade-off:* Chosen for low latency in the POC. For production, this would be moved to **Redis** to support horizontal scaling across multiple server instances.
- **Database (MongoDB):** Selected for its schema-less flexibility (perfect for varying property attributes) and atomic `findAndModify` for generating sequential IDs safely across concurrent requests.

---

## 🖥️ 2. Frontend Architecture

The frontend is a **React SPA** with a "Neobrutalist" design system, prioritizing high visibility and clear status indicators for agents in the field.

### **Interaction Strategy**
- **Microphone Integration:** Uses the Browser `MediaRecorder` API. It records in a "Hold-to-Talk" manner to ensure the agent intentionally submits commands, reducing background noise pollution.
- **Request Lifecycle:**
    1.  **Recording:** Visualized via a real-time waveform.
    2.  **Submission:** Sends a single WebM/Opus blob to ensure high audio quality for Whisper.
    3.  **Awaiting Feedback:** The UI shows animated pulses and status badges (Transcribing... -> Parsing... -> Processing...).
- **Voice Output Handling:** Uses the **Web Speech API (`SpeechSynthesis`)**. This is cost-effective and provides instant playback without the network latency of external TTS providers like ElevenLabs.
- **User Trust Indicators:**
    - **Live Transcripts:** Agents see exactly what the AI heard.
    - **Confidence Scores:** The UI displays a confidence bar; if the AI is unsure (< 70%), it refuses to mutate data and asks for clarification.
    - **Operation Reasonings:** The AI explains *why* it performed an action (e.g., *"Parsed 'Update L101' as a price change"*).

---

## ⚖️ 3. Engineering Trade-offs & Assumptions

| Feature | Design Choice | Rationale / Trade-off |
| :--- | :--- | :--- |
| **STT/LLM** | **Groq Cloud** | *Trade-off:* External dependency vs. Speed. Groq's LPU provides near-instant (sub-500ms) parsing, which is critical for a "voice" experience. |
| **TTS** | **Browser Synthesis** | *Trade-off:* Generic voice vs. Latency. Browser TTS is free and local, avoiding an extra 1-2s delay associated with high-quality cloud TTS. |
| **Concurrency** | **Async Locks** | Uses `asyncio.Lock` per session to prevent race conditions where two simultaneous voice commands might corrupt a single user's state. |
| **Session** | **UUID-based** | Assumes the frontend will initialize a session on load. No formal login is implemented for this POC, but the architecture is ready for Auth0/JWT integration. |

---

## 🚨 4. Failure Scenarios & Reliability

1.  **Audio Noise / Low Confidence:** If the LLM confidence score falls below a threshold, the system triggers a talk-back: *"I'm not confident about that request. Could you please repeat?"*
2.  **Entity Ambiguity (The Conflict Flow):**
    - If a user says *"Create DLF Midtown"* but it already exists, the system doesn't error.
    - It saves the data in a `PendingOperation` and asks: *"DLF Midtown already exists. Do you want to update it instead?"*
    - The agent simply says *"Yes"* to confirm, and the state machine executes the update.
3.  **Network Resilience:** The WebSocket client includes an **auto-reconnect with exponential backoff**. If the agent enters an elevator, the UI clearly shows "Offline" and restores the pipe once they emerge.
4.  **Audio Length:** Enforces a minimum 1s and maximum 10s recording to prevent truncated commands or accidental infinite recordings.

---

## 🚀 5. Getting Started

### **Environment Setup**
1.  **Groq API Key:** Obtain one from [console.groq.com](https://console.groq.com).
2.  **Python & Node:** Ensure you have Python 3.11+ and Node 20+.
3.  **MongoDB:** Run via Docker or use a local instance at `localhost:27017`.

### **Installation**
```bash


# Setup Backend
cd server
cp .env.example .env  # Add your GROQ_API_KEY
uv run uvicorn app.main:app --reload --port 8000

# Setup Frontend (new terminal)
cd client
npm install
npm run dev           # Opens at http://localhost:3000
```



---

## 🧪 6. Minimal Demo Flow
1.  **Hold Mic Button:** Say *"Create DLF Midtown price 7 crore status vacant"*.
2.  **Voice Feedback:** The app says *"Successfully created listing DLF Midtown with ID L001."* 🔊
3.  **Real-time Update:** Notice the listing appearing in the table with ID `L001`.
4.  **Confirming Conflict:** Hold mic and say *"Create DLF Midtown"*. The app detects the duplicate and asks to update. Say *"Yes"* to see the feedback mechanism in action.
5.  **ID-based Update:** Say *"Update L001 price to 8 crore"*. The app uses the ID to unambiguously target the correct listing.

---

## 🌟 7. Future Roadmap: UX & Efficiency Improvements

While the current POC uses IDs for disambiguation, the system can be evolved for even better UX and efficiency:

### **1. Hierarchical Project-Based Structure**
Currently, agents use IDs (like `L001`) which can be mentally taxing for non-technical users. A more intuitive approach would be a **Project -> Unit** hierarchy:
- **Location First:** Agents first create/select a "Project" (e.g., *DLF Midtown* or *Prestige Tower*).
- **Natural Commands:** Once inside a project context, they can say *"Update the 4 BHK price"* or *"Mark the penthouse as sold"*. 
- **UX Benefit:** This eliminates the need to remember abstract IDs and mimics how real estate agents naturally describe properties.

### **2. Contextual Memory (Anaphora Resolution)**
Implementing conversational state that remembers the *last mentioned* entity.
- *Agent:* "Show DLF Midtown." 
- *System:* "Showing DLF Midtown, price 7 CR."
- *Agent:* "Update **its** price to 8 CR." (The system knows "its" refers to DLF Midtown).

### **3. Neural TTS & Emotional Intelligence**
Upgrading from basic browser speech to **Neural TTS (e.g., ElevenLabs)** to provide a more "human" and professional sounding assistant. The tone could even adjust to sound more urgent for success messages vs. neutral for data readouts.

### **4. Advanced Multilingual Support (Hinglish)**
In many markets like India, agents frequently switch between English and Hindi. Improving the STT/LLM pipeline to handle code-switching (*"DLF Midtown ka price 8 crore kar do"*) would significantly lower the barrier to entry.

---
*Built for Amatyaa POC by Vidit (SDE Intern Candidate)*


