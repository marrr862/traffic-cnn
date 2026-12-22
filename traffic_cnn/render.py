"""The annotated video, the live preview for the interface and an H.264 fallback for browsers."""
import json
import shutil
import subprocess
from time import perf_counter


class Renderer:
    """Draws tracks, lines, the calibrated zone and speeds on each frame and writes annotated.mp4."""
    def __init__(self, out, fps, width, height):
        import cv2
        self.out, self.w, self.h = out, width, height
        self.codec = 'avc1'
        self.writer = cv2.VideoWriter(str(out/'annotated.mp4'),cv2.VideoWriter_fourcc(*self.codec),fps,(width,height))
        if not self.writer.isOpened():
            self.writer.release()
            self.codec = 'mp4v'
            self.writer = cv2.VideoWriter(str(out/'annotated.mp4'),cv2.VideoWriter_fourcc(*self.codec),fps,(width,height))
        if not self.writer.isOpened():
            raise ValueError('Cannot create output video')
        self.last_preview = 0.0
        self.display = None

    def draw(self, result, paths, calibration, labels, line, extra_lines, crossings, in_zone):
        import cv2
        import numpy as np
        w, h = self.w, self.h
        display = result.plot()
        for trail in paths.values():
            if len(trail) > 1:
                cv2.polylines(display,[np.array(trail,dtype=np.int32)],False,(0,150,255),2)
        scale = max(1.0,w/1280)
        if calibration is not None:
            cv2.polylines(display,[np.array(calibration.image_points,dtype=np.int32)],True,(255,255,0),max(1,int(2*scale)))
        for box,text in labels:
            origin = (int(box[0]),min(h-5,int(box[3]+28*scale)))
            cv2.putText(display,text,origin,cv2.FONT_HERSHEY_SIMPLEX,0.8*scale,(0,0,0),int(5*scale))
            cv2.putText(display,text,origin,cv2.FONT_HERSHEY_SIMPLEX,0.8*scale,(255,255,255),int(2*scale))
        cv2.line(display,tuple(map(int,line[:2])),tuple(map(int,line[2:])),(0,255,255),max(2,int(2*scale)))
        for extra in extra_lines:
            cv2.line(display,tuple(map(int,extra[:2])),tuple(map(int,extra[2:])),(255,0,255),max(2,int(2*scale)))
        hud = f'Crossings: {crossings}'
        if calibration is not None:
            hud += f' | In zone: {in_zone}'
        cv2.putText(display,hud,(15,int(40*scale)),cv2.FONT_HERSHEY_SIMPLEX,1.0*scale,(0,0,0),int(6*scale))
        cv2.putText(display,hud,(15,int(40*scale)),cv2.FONT_HERSHEY_SIMPLEX,1.0*scale,(0,255,255),int(2*scale))
        self.writer.write(display)
        self.display = display

    def preview(self):
        """Live preview for the interface (small JPEG, replaced atomically), at most twice a second."""
        import cv2
        if perf_counter()-self.last_preview < 0.5:
            return
        self.last_preview = perf_counter()
        display = self.display
        small = cv2.resize(display,(960,round(self.h*960/self.w))) if self.w > 960 else display
        cv2.imwrite(str(self.out/'preview.tmp.jpg'),small,[cv2.IMWRITE_JPEG_QUALITY,80])
        (self.out/'preview.tmp.jpg').replace(self.out/'preview.jpg')

    def close(self):
        self.writer.release()
        if self.codec == 'mp4v':
            browser_playable(self.out)


def browser_playable(out):
    """Re-encode an mp4v video to H.264 with ffmpeg when available (OpenCV wheels on Linux lack an H.264 encoder)."""
    ffmpeg = shutil.which('ffmpeg')
    video = out/'annotated.mp4'
    if not ffmpeg or not video.is_file():
        return
    temporary = out/'annotated.h264.mp4'
    result = subprocess.run([ffmpeg,'-y','-loglevel','error','-i',str(video),'-c:v','libx264','-pix_fmt','yuv420p',
                             '-preset','veryfast','-movflags','+faststart',str(temporary)])
    if result.returncode != 0 or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        return
    temporary.replace(video)
    summary_path = out/'summary.json'
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding='utf-8'))
        summary['video_codec'] = 'avc1'
        summary_path.write_text(json.dumps(summary,indent=2),encoding='utf-8')
