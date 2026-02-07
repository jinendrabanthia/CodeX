from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import json
import numpy as np
from collections import defaultdict, Counter
import re
import torch
from torch import nn
from django.contrib.sessions.middleware import SessionMiddleware
from django.http import HttpRequest
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

# Load and train on dataset
with open('api/Conversational_Transcript_Dataset.json', 'r') as f:
    data = json.load(f)['transcripts']

# Preprocess
def tokenize(text):
    return re.findall(r'\w+', text.lower())

documents = []
metadata = []
intents = []
unique_intents = list(set(t['intent'] for t in data))
intent_to_label = {intent: i for i, intent in enumerate(unique_intents)}
for t in data:
    full_text = ' '.join([turn['text'] for turn in t['conversation']])
    full_text = full_text.replace('(truncated 17192534 characters)', '')  # Clean truncation
    documents.append(tokenize(full_text))
    metadata.append({
        'id': t['transcript_id'],
        'intent': t['intent'],
        'reason': t['reason_for_call'],
        'domain': t['domain']
    })
    intents.append(intent_to_label[t['intent']])

# Train TF-IDF
df = defaultdict(int)
for doc in documents:
    for word in set(doc):
        df[word] += 1
N = len(documents)
idf = {word: np.log(N / (df[word] + 1)) for word in df}
all_words = sorted(set(word for doc in documents for word in doc))
word_to_idx = {word: i for i, word in enumerate(all_words)}
vec_matrix = np.zeros((N, len(all_words)))
for i, doc in enumerate(documents):
    tf = Counter(doc)
    for word, count in tf.items():
        idx = word_to_idx[word]
        vec_matrix[i, idx] = (count / len(doc)) * idf[word]
norms = np.linalg.norm(vec_matrix, axis=1)
vec_matrix /= norms[:, np.newaxis] + 1e-8

# Train simple Torch classifier for intents (bag-of-words input)
class IntentClassifier(nn.Module):
    def __init__(self, input_dim, num_classes):
        super().__init__()
        self.fc = nn.Sequential(
            nn.Linear(input_dim, 128),
            nn.ReLU(),
            nn.Linear(128, num_classes)
        )

    def forward(self, x):
        return self.fc(x)

model = IntentClassifier(len(all_words), len(unique_intents))
criterion = nn.CrossEntropyLoss()
optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
# Bag-of-words features (simple count for training)
bow_matrix = np.zeros((N, len(all_words)))
for i, doc in enumerate(documents):
    tf = Counter(doc)
    for word, count in tf.items():
        bow_matrix[i, word_to_idx[word]] = count
X_train = torch.tensor(bow_matrix, dtype=torch.float32)
y_train = torch.tensor(intents, dtype=torch.long)

# Train (efficient, 100 epochs on small data)
for epoch in range(100):
    optimizer.zero_grad()
    outputs = model(X_train)
    loss = criterion(outputs, y_train)
    loss.backward()
    optimizer.step()

# For inference
label_to_intent = {v: k for k, v in intent_to_label.items()}

class QueryView(APIView):
    def post(self, request: HttpRequest):
        middleware = SessionMiddleware(lambda: None)
        middleware.process_request(request)
        request.session.save()

        query = request.data.get('query')
        session_id = request.data.get('session_id', 'default')
        prior_context = request.session.get(session_id, "")

        if not query:
            return Response({"error": "Query required"}, status=status.HTTP_400_BAD_REQUEST)

        # Retrieve with TF-IDF
        q_tokens = tokenize(query)
        q_tf = Counter(q_tokens)
        q_vec = np.zeros(len(all_words))
        for word, count in q_tf.items():
            idx = word_to_idx.get(word)
            if idx is not None:
                q_vec[idx] = (count / len(q_tokens)) * idf.get(word, 0)
        q_norm = np.linalg.norm(q_vec)
        q_vec /= q_norm + 1e-8
        sim = np.dot(vec_matrix, q_vec)
        top_idx = np.argsort(sim)[-5:][::-1]  # Top 5

        # Classify query for intent (using BoW)
        q_bow = np.zeros(len(all_words))
        for word in q_tokens:
            idx = word_to_idx.get(word)
            if idx is not None:
                q_bow[idx] += 1
        q_tensor = torch.tensor([q_bow], dtype=torch.float32)
        with torch.no_grad():
            pred_label = model(q_tensor).argmax(1).item()
        pred_intent = label_to_intent[pred_label]

        # Evidence and causal
        evidence = []
        for idx in top_idx:
            m = metadata[idx]
            # Extract spans: simple keyword match from query
            conv = data[idx]['conversation']
            spans = [turn['text'] for turn in conv if any(word in turn['text'].lower() for word in q_tokens)]
            evidence.append(f"ID: {m['id']}, Intent: {m['intent']}, Spans: {spans[:2]}")  # Top 2 spans

        # Causal explanation (template, causal focus)
        explanation = f"Causal factors leading to {pred_intent}: {metadata[top_idx[0]]['reason']}. Patterns evolve as frustration builds from repeated issues. Prior context: {prior_context}"

        # Update context
        new_context = prior_context + f"\nQuery: {query}\nResponse: {explanation}"
        request.session[session_id] = new_context
            
        @require_http_methods(["GET", "POST"])
        def query_api(request):
            return JsonResponse({
                "status": "ok",
                "message": "query_api endpoint is working"
            })
