// Text lines with boxes from page images, using the macOS Vision framework.
// Usage: vision_ocr <image> [<image> ...]
// Prints one JSON object per image: {"image": path, "lines": [{"text", "box": [x0,y0,x1,y1], "conf"}]}
// Boxes are normalized to the image, origin top-left (the same convention as lb/parse.py).
import Foundation
import Vision

func ocr(_ path: String) -> [String: Any] {
    let url = URL(fileURLWithPath: path)
    var lines: [[String: Any]] = []
    let req = VNRecognizeTextRequest { r, _ in
        for case let o as VNRecognizedTextObservation in r.results ?? [] {
            guard let c = o.topCandidates(1).first else { continue }
            let b = o.boundingBox  // origin bottom-left
            lines.append(["text": c.string,
                          "box": [b.minX, 1 - b.maxY, b.maxX, 1 - b.minY],
                          "conf": c.confidence])
        }
    }
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["ko-KR", "en-US"]
    req.usesLanguageCorrection = true
    let h = VNImageRequestHandler(url: url, options: [:])
    do { try h.perform([req]) } catch { return ["image": path, "error": "\(error)", "lines": []] }
    return ["image": path, "lines": lines]
}

for p in CommandLine.arguments.dropFirst() {
    let d = try! JSONSerialization.data(withJSONObject: ocr(p), options: [])
    FileHandle.standardOutput.write(d)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
}
