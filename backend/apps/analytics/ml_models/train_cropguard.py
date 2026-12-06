import os
import json
import pathlib

import numpy as np
import tensorflow as tf
from sklearn.utils.class_weight import compute_class_weight
from tensorflow.keras import Model, layers
from tensorflow.keras.applications import MobileNetV2
from tensorflow.keras.preprocessing.image import ImageDataGenerator


# =========================
# Configuration
# =========================
IMAGE_SIZE = (224, 224)
BATCH_SIZE = 32
EPOCHS_FROZEN = 10
EPOCHS_FINE = 10
LEARNING_RATE = 1e-4
CONFIDENCE_THRESHOLD = 0.70

DATASET_DIR = pathlib.Path(
    os.path.expanduser("~/PlantVillage Dataset (Labeled)/Color Images/")
)
SCRIPT_DIR = pathlib.Path(__file__).parent
OUTPUT_DIR = SCRIPT_DIR / "output"

ALLOWED_CLASSES = [
    "Corn_(maize)__Cercospora_leaf_spot Gray_leaf_spot",
    "Corn_(maize)__Common_rust_",
    "Corn_(maize)__healthy",
    "Corn_(maize)__Northern_Leaf_Blight",
]

# PlantVillage commonly ships maize classes with triple underscores after "(maize)".
# Keep canonical names above for outputs, while resolving dataset folder aliases here.
DATASET_CLASS_ALIASES = {
    class_name: class_name.replace("Corn_(maize)__", "Corn_(maize)___")
    for class_name in ALLOWED_CLASSES
}

DISPLAY_NAMES = {
    "Corn_(maize)__Cercospora_leaf_spot Gray_leaf_spot": "Gray Leaf Spot (Maize)",
    "Corn_(maize)__Common_rust_": "Common Rust (Maize)",
    "Corn_(maize)__healthy": "Healthy (Maize)",
    "Corn_(maize)__Northern_Leaf_Blight": "Northern Leaf Blight (Maize)",
}

ADVISORY_BY_CLASS = {
    "Corn_(maize)__Cercospora_leaf_spot Gray_leaf_spot": "Apply Mancozeb or Propiconazole fungicide. Remove and destroy infected leaves. Improve air circulation between rows. Avoid overhead irrigation. Contact MoA: 0800 101 090",
    "Corn_(maize)__Common_rust_": "Apply fungicide early (Azoxystrobin or Propiconazole). Plant resistant varieties next season. Report to your Camp Extension Officer for camp-level monitoring.",
    "Corn_(maize)__healthy": "Your maize crop looks healthy. Continue good agronomic practices — proper spacing, timely weeding, and balanced fertilizer application.",
    "Corn_(maize)__Northern_Leaf_Blight": "Apply Mancozeb fungicide immediately. Remove severely infected plants. Rotate crops next season. Report to your Camp Extension Officer. Contact MoA: 0800 101 090",
}

SEVERITY_BY_CLASS = {
    "Corn_(maize)__Cercospora_leaf_spot Gray_leaf_spot": "MEDIUM",
    "Corn_(maize)__Common_rust_": "MEDIUM",
    "Corn_(maize)__healthy": "LOW",
    "Corn_(maize)__Northern_Leaf_Blight": "HIGH",
}


# 1. IMPORTS
# (Implemented above)


# 2. PRE-FLIGHT CHECK
if not DATASET_DIR.exists() or not DATASET_DIR.is_dir():
    print(f"✗ Dataset directory not found: {DATASET_DIR}")
    print("Please download PlantVillage and place it at:")
    print("~/PlantVillage Dataset (Labeled)/Color Images/")
    exit(1)

missing_folders = []
image_counts = {}
valid_ext = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}
resolved_dataset_classes = {}

for class_name in ALLOWED_CLASSES:
    preferred_dir = DATASET_DIR / class_name
    alias_name = DATASET_CLASS_ALIASES[class_name]
    alias_dir = DATASET_DIR / alias_name

    if preferred_dir.exists() and preferred_dir.is_dir():
        dataset_class_name = class_name
        class_dir = preferred_dir
    elif alias_dir.exists() and alias_dir.is_dir():
        dataset_class_name = alias_name
        class_dir = alias_dir
        print(f"ℹ Using dataset alias folder for {class_name}: {alias_name}")
    else:
        missing_folders.append(class_name)
        continue

    resolved_dataset_classes[class_name] = dataset_class_name

    count = sum(
        1
        for p in class_dir.iterdir()
        if p.is_file() and p.suffix.lower() in valid_ext
    )
    image_counts[class_name] = count

if missing_folders:
    print("✗ Missing required class folders:")
    for folder in missing_folders:
        print(f"  - {folder}")
    print(f"Checked under: {DATASET_DIR}")
    exit(1)

total_images = 0
print("Image counts per class:")
for class_name in ALLOWED_CLASSES:
    class_count = image_counts.get(class_name, 0)
    total_images += class_count
    print(f"  - {class_name}: {class_count}")

print(f"Total image count: {total_images}")
print(f"Output directory: {OUTPUT_DIR}")

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
print("✓ Pre-flight checks passed. Starting training...")

DATASET_CLASSES_ORDERED = [resolved_dataset_classes[c] for c in ALLOWED_CLASSES]


# 3. DATA LOADERS
datagen = ImageDataGenerator(
    rescale=1.0 / 255,
    rotation_range=20,
    width_shift_range=0.2,
    height_shift_range=0.2,
    horizontal_flip=True,
    zoom_range=0.2,
    brightness_range=[0.8, 1.2],
    validation_split=0.2,
)

train_gen = datagen.flow_from_directory(
    directory=str(DATASET_DIR),
    target_size=IMAGE_SIZE,
    batch_size=BATCH_SIZE,
    class_mode="categorical",
    classes=DATASET_CLASSES_ORDERED,
    subset="training",
    shuffle=True,
)

val_gen = datagen.flow_from_directory(
    directory=str(DATASET_DIR),
    target_size=IMAGE_SIZE,
    batch_size=BATCH_SIZE,
    class_mode="categorical",
    classes=DATASET_CLASSES_ORDERED,
    subset="validation",
    shuffle=False,
)

class_indices_path = OUTPUT_DIR / "class_indices.json"
canonical_class_indices = {
    canonical_name: train_gen.class_indices[resolved_dataset_classes[canonical_name]]
    for canonical_name in ALLOWED_CLASSES
}
with class_indices_path.open("w", encoding="utf-8") as f:
    json.dump(canonical_class_indices, f, indent=2, ensure_ascii=False)
print(f"Saved class indices: {class_indices_path}")


# 4. CLASS WEIGHTS
y_train = train_gen.classes
class_ids = np.unique(y_train)
weights_array = compute_class_weight(
    class_weight="balanced",
    classes=class_ids,
    y=y_train,
)
class_weights = {int(class_id): float(weight) for class_id, weight in zip(class_ids, weights_array)}

print("Class weights:")
inverse_indices = {v: k for k, v in canonical_class_indices.items()}
for class_id in sorted(class_weights.keys()):
    class_name = inverse_indices[class_id]
    print(f"  - {class_name} (idx {class_id}): {class_weights[class_id]:.4f}")


# 5. MODEL ARCHITECTURE — MobileNetV2 Transfer Learning
base_model = MobileNetV2(
    input_shape=(IMAGE_SIZE[0], IMAGE_SIZE[1], 3),
    include_top=False,
    weights="imagenet",
)
base_model.trainable = False

inputs = tf.keras.Input(shape=(IMAGE_SIZE[0], IMAGE_SIZE[1], 3))
x = base_model(inputs, training=False)
x = layers.GlobalAveragePooling2D()(x)
x = layers.Dropout(0.3)(x)
x = layers.Dense(128, activation="relu")(x)
x = layers.Dropout(0.2)(x)
outputs = layers.Dense(len(ALLOWED_CLASSES), activation="softmax")(x)
model = Model(inputs, outputs)

model.compile(
    optimizer=tf.keras.optimizers.Adam(LEARNING_RATE),
    loss="categorical_crossentropy",
    metrics=["accuracy"],
)

print(f"Total parameters: {model.count_params():,}")


# 6. PHASE 1 — Train head only (base frozen)
phase1_callbacks = [
    tf.keras.callbacks.EarlyStopping(
        monitor="val_accuracy",
        patience=3,
        restore_best_weights=True,
    ),
    tf.keras.callbacks.ReduceLROnPlateau(
        monitor="val_loss",
        patience=2,
        factor=0.5,
    ),
]

history_phase1 = model.fit(
    train_gen,
    validation_data=val_gen,
    epochs=EPOCHS_FROZEN,
    class_weight=class_weights,
    callbacks=phase1_callbacks,
    verbose=1,
)

best_phase1_val_acc = max(history_phase1.history.get("val_accuracy", [0.0]))
print(f"Phase 1 best val_accuracy: {best_phase1_val_acc:.4f}")


# 7. PHASE 2 — Fine-tune top 30 layers of base model
base_model.trainable = True
for layer in base_model.layers[:-30]:
    layer.trainable = False

model.compile(
    optimizer=tf.keras.optimizers.Adam(LEARNING_RATE / 10),
    loss="categorical_crossentropy",
    metrics=["accuracy"],
)

best_model_path = OUTPUT_DIR / "best_model.keras"
phase2_callbacks = [
    tf.keras.callbacks.EarlyStopping(
        monitor="val_accuracy",
        patience=3,
        restore_best_weights=True,
    ),
    tf.keras.callbacks.ModelCheckpoint(
        filepath=str(best_model_path),
        monitor="val_accuracy",
        save_best_only=True,
        save_weights_only=True,
    ),
]

history_phase2 = model.fit(
    train_gen,
    validation_data=val_gen,
    epochs=EPOCHS_FINE,
    class_weight=class_weights,
    callbacks=phase2_callbacks,
    verbose=1,
)

best_phase2_val_acc = max(history_phase2.history.get("val_accuracy", [0.0]))
print(f"Phase 2 best val_accuracy: {best_phase2_val_acc:.4f}")

# Save full best model after EarlyStopping restores best weights.
model.save(best_model_path)
print(f"Saved best checkpoint: {best_model_path}")


# 8. FINAL EVALUATION
val_loss, val_accuracy = model.evaluate(val_gen, verbose=1)
print(f"Validation Accuracy: {val_accuracy:.4f}")
print(f"Validation Loss: {val_loss:.4f}")

if val_accuracy >= 0.90:
    print("✓ Excellent — ready for Flutter")
elif val_accuracy >= 0.85:
    print("✓ Good — acceptable for MVP demo")
else:
    print("⚠ Below 85% — consider more epochs")


# 9. TFLITE EXPORT
tflite_path = OUTPUT_DIR / "cropguard_v1.tflite"
converter = tf.lite.TFLiteConverter.from_keras_model(model)
converter.optimizations = [tf.lite.Optimize.DEFAULT]
tflite_model = converter.convert()
tflite_path.write_bytes(tflite_model)

tflite_size_mb = tflite_path.stat().st_size / (1024 * 1024)
print(f"Saved TFLite model: {tflite_path}")
print(f"TFLite model size: {tflite_size_mb:.2f} MB")
if tflite_size_mb > 15:
    print("⚠ Model is larger than 15MB. Consider full int8 quantization.")


# 10. GENERATE OUTPUT FILES
labels_path = OUTPUT_DIR / "cropguard_labels.txt"
ordered_raw_classes = [
    class_name
    for class_name, _index in sorted(canonical_class_indices.items(), key=lambda x: x[1])
]
ordered_display_labels = [DISPLAY_NAMES[class_name] for class_name in ordered_raw_classes]

with labels_path.open("w", encoding="utf-8") as f:
    f.write("\n".join(ordered_display_labels))
    f.write("\n")
print(f"Saved labels file: {labels_path}")

advisories_path = OUTPUT_DIR / "cropguard_advisories.json"
advisories_payload = {}
for class_name in ordered_raw_classes:
    display_name = DISPLAY_NAMES[class_name]
    advisories_payload[display_name] = {
        "advisory": ADVISORY_BY_CLASS[class_name],
        "severity": SEVERITY_BY_CLASS[class_name],
        "crop": "Maize",
    }

with advisories_path.open("w", encoding="utf-8") as f:
    json.dump(advisories_payload, f, indent=2, ensure_ascii=False)
print(f"Saved advisories file: {advisories_path}")
print(f"Saved class indices file: {class_indices_path}")


# 11. FINAL SUMMARY
print("\n" + "=" * 56)
print("CropGuard Training Summary")
print("=" * 56)
print(f"Classes trained:      {len(ALLOWED_CLASSES)}")
print(f"Training images:      {train_gen.samples}")
print(f"Validation images:    {val_gen.samples}")
print(f"Validation accuracy:  {val_accuracy * 100:.2f}%")
print(f"TFLite model size:    {tflite_size_mb:.2f} MB")
print(f"Output directory:     {OUTPUT_DIR}")
print("=" * 56)

print("Copy these files to mobile/ulimiconnect_field/assets/:")
print("  → output/cropguard_v1.tflite")
print("  → output/cropguard_labels.txt")
print("  → output/cropguard_advisories.json")
print(f"Confidence threshold: {CONFIDENCE_THRESHOLD}")
