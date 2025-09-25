import cv2
import os
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
import torchvision.transforms as transforms
from torchvision.models import resnet18, ResNet18_Weights
from torch.utils.data import DataLoader, Dataset

# Set device
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Extract frames and label them properly
def extract_frames(video_path, frame_interval=5):
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video file: {video_path}")

    frames, labels = [], []
    frame_count = 0
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        if frame_count % frame_interval == 0:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.resize(gray, (100, 100))
            frames.append(gray)

            # Improved eye state detection using adaptive thresholding
            median_intensity = np.median(gray)
            if median_intensity > 150:
                labels.append(0)  # Open eye
            elif 100 < median_intensity <= 150:
                labels.append(1)  # Partial blink
            else:
                labels.append(2)  # Fully closed eye
        frame_count += 1
    cap.release()
    return np.array(frames), np.array(labels)

# Define Siamese CNN
class SiameseCNN(nn.Module):
    def _init_(self):
        super(SiameseCNN, self)._init_()
        base_model = resnet18(weights=ResNet18_Weights.IMAGENET1K_V1)
        self.feature_extractor = nn.Sequential(*list(base_model.children())[:-1])
        self.fc = nn.Linear(512, 256)

    def forward_one(self, x):
        x = self.feature_extractor(x)
        x = x.view(x.size(0), -1)
        x = self.fc(x)
        return x

    def forward(self, x1, x2):
        return self.forward_one(x1), self.forward_one(x2)

# Define BiLSTM Model
class BiLSTM(nn.Module):
    def _init_(self, input_size=256, hidden_size=128, num_layers=2, num_classes=3):
        super(BiLSTM, self)._init_()
        self.lstm = nn.LSTM(input_size, hidden_size, num_layers, batch_first=True, bidirectional=True)
        self.fc = nn.Linear(hidden_size * 2, num_classes)

    def forward(self, x):
        x, _ = self.lstm(x)
        return self.fc(x[:, -1, :])

# Custom Dataset for Video
class VideoBlinkDataset(Dataset):
    def _init_(self, video_path, transform=None, frame_interval=5):
        self.frames, self.labels = extract_frames(video_path, frame_interval)
        self.transform = transform

    def _len_(self):
        return len(self.frames)

    def _getitem_(self, idx):
        image = np.stack([self.frames[idx]] * 3, axis=-1)
        image = self.transform(image) if self.transform else image
        label = torch.tensor(self.labels[idx], dtype=torch.long)
        return image, label

# Define transforms
train_transform = transforms.Compose([
    transforms.ToPILImage(),
    transforms.ToTensor(),
    transforms.Normalize((0.5,), (0.5,))
])

train_video_path = "/content/WhatsApp Video 2025-02-22 at 19.56.04.mp4"
test_video_path = "/content/WhatsApp Video 2025-02-26 at 21.36.32.mp4"

# Load Data
train_dataset = VideoBlinkDataset(train_video_path, transform=train_transform)
train_loader = DataLoader(train_dataset, batch_size=32, shuffle=True)

# Train Model
def train_model(train_loader, model_cnn, model_lstm, criterion, optimizer, num_epochs=10):
    model_cnn.train()
    model_lstm.train()

    for epoch in range(num_epochs):
        total_loss = 0.0
        correct, total = 0, 0

        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)

            optimizer.zero_grad()
            features = model_cnn.forward_one(images)
            features = features.unsqueeze(1)
            outputs = model_lstm(features)

            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()
            total_loss += loss.item()

            _, predicted = torch.max(outputs, 1)
            correct += (predicted == labels).sum().item()
            total += labels.size(0)

        accuracy = 100 * correct / total
        print(f"Epoch {epoch+1}/{num_epochs}, Loss: {total_loss/len(train_loader):.4f}, Accuracy: {accuracy:.2f}%")

# Initialize Models
model_cnn = SiameseCNN().to(device)
model_lstm = BiLSTM().to(device)
criterion = nn.CrossEntropyLoss()
optimizer = optim.Adam(list(model_cnn.parameters()) + list(model_lstm.parameters()), lr=0.001)

train_model(train_loader, model_cnn, model_lstm, criterion, optimizer)

# Test Model with Blink Calculation
def test_model(video_path, model_cnn, model_lstm):
    test_dataset = VideoBlinkDataset(video_path, transform=train_transform)
    test_loader = DataLoader(test_dataset, batch_size=1, shuffle=False)

    predictions, ground_truth = [], []
    blink_count, last_state = 0, 0

    with torch.no_grad():
        for images, labels in test_loader:
            images, labels = images.to(device), labels.to(device)
            features = model_cnn.forward_one(images)
            features = features.unsqueeze(1)
            outputs = model_lstm(features)
            predicted = torch.argmax(outputs, dim=1).item()

            predictions.append(predicted)
            ground_truth.append(labels.item())

            if last_state == 0 and predicted == 2:
                last_state = 2
            elif last_state == 2 and predicted == 0:
                blink_count += 1
                last_state = 0
            else:
                last_state = predicted

    accuracy = np.mean(np.array(predictions) == np.array(ground_truth)) * 100
    print(f'Blink Count: {blink_count}, Accuracy: {accuracy:.2f}%')
    return np.array(predictions)

# Run Testing
test_model(test_video_path, model_cnn, model_lstm)