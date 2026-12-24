/** PUTs a file to a presigned URL. XMLHttpRequest, because fetch cannot
 * report upload progress. */
export function putFile(url: string, file: File, onProgress: (percent: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.floor((e.loaded / e.total) * 100))
    }
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new Error(`Object storage refused the upload (HTTP ${xhr.status}).`))
    xhr.onerror = () => reject(new Error('Could not reach object storage.'))
    xhr.send(file)
  })
}
