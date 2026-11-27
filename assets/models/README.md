# Modelli

- `speech.rnnn`: modello RNNoise (formato "rnnoise-nu model file version 1") per il filtro `arnndn` di ffmpeg, che mette la voce in primo piano. Copiato da `wastedclips-studio/assets/models/`. Il formato è quello dei modelli di GregorR/rnnoise-models; quale dei modelli sia e con quale licenza è **da verificare** prima di distribuire il repo ad altri.
- `face_detection_yunet_2023mar.onnx`: YuNet, il rilevatore di volti di OpenCV (licenza MIT, © 2020 Shiqi Yu; modello da `opencv/opencv_zoo`, scaricato dal mirror ufficiale `huggingface.co/opencv/face_detection_yunet`, sha256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`, 232 KB). Serve al ritaglio che segue il volto. Trova volti da circa 10 a 300 pixel: per questo si analizzano fotogrammi larghi 640 pixel.
