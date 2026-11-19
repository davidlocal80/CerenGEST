;;; cajetin.lsp - CerenGEST (P8). Rellena los atributos del cajetín con los datos del expediente.
;;;
;;; Uso: APPLOAD cajetin.lsp y escribir CAJETIN. Pide el archivo <código>_cajetin.txt que CerenGEST deja en la
;;; carpeta del expediente («Exportar datos para el cajetín») y cambia el valor de todos los atributos de todos los
;;; bloques del dibujo cuya etiqueta coincida con una del archivo (PROMOTOR_NOMBRE, OBRA_PEM...). No toca nada más.
;;;
;;; El archivo va en ANSI (cp1252). Líneas «ETIQUETA = valor»; las que empiezan por «;» son comentarios.
;;;
;;; SIN PROBAR con un plano real del estudio (pendiente de que David deje uno con el bloque del cajetín).

(vl-load-com)

(defun cajetin:recortar (texto)
  (vl-string-trim " \t" texto))

(defun cajetin:leer (ruta / f linea pos datos)
  (setq datos '())
  (if (setq f (open ruta "r"))
    (progn
      (while (setq linea (read-line f))
        (if (and (> (strlen linea) 0)
                 (/= (substr linea 1 1) ";")
                 (setq pos (vl-string-search " = " linea)))
          (setq datos (cons (cons (strcase (cajetin:recortar (substr linea 1 pos)))
                                  (substr linea (+ pos 4)))
                            datos))))
      (close f)))
  datos)

(defun c:CAJETIN (/ ruta datos sel i bloque atributos n valor)
  (setq ruta (getfiled "Datos del cajetín exportados por CerenGEST" "" "txt" 0))
  (cond
    ((not ruta) (princ "\nCancelado."))
    ((not (setq datos (cajetin:leer ruta))) (princ "\nEl archivo no tiene datos («ETIQUETA = valor»)."))
    (t
     (setq n 0)
     (if (setq sel (ssget "_X" '((0 . "INSERT") (66 . 1))))
       (progn
         (setq i 0)
         (repeat (sslength sel)
           (setq bloque (vlax-ename->vla-object (ssname sel i)))
           (setq atributos (vlax-invoke bloque 'GetAttributes))
           (foreach a atributos
             (if (setq valor (cdr (assoc (strcase (vla-get-TagString a)) datos)))
               (progn (vla-put-TextString a valor) (setq n (1+ n)))))
           (setq i (1+ i)))))
     (vla-Regen (vla-get-ActiveDocument (vlax-get-acad-object)) acAllViewports)
     (princ (strcat "\nCajetín: " (itoa n) " atributo(s) rellenados con " (itoa (length datos)) " dato(s) del archivo."))))
  (princ))

(princ "\nCerenGEST: escribe CAJETIN para rellenar el cajetín con los datos del expediente.")
(princ)
