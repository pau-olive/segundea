-- Negociador: estado interno de la estrategia, ritmo humano y tope de chats nuevos por día.
ALTER TABLE negociaciones ADD COLUMN IF NOT EXISTS fase            text;          -- 'preguntas'|'oferta'|'contraoferta'|'final'|'cerrada'|'fin'
ALTER TABLE negociaciones ADD COLUMN IF NOT EXISTS datos           jsonb NOT NULL DEFAULT '{}';
    -- {"escalera":[150,170,180],"paso":0,"maximo_original":..,"preguntas":[..],"problemas":[..],
    --  "ultima_cifra_vendedor":..,"perdida_en":..,"precio_al_perder":..,"recordatorios":0,"reaperturas":0,"usadas":[..]}
ALTER TABLE negociaciones ADD COLUMN IF NOT EXISTS programado_para timestamptz;   -- cuándo tocaría enviar el borrador pendiente (hora humana)
ALTER TABLE negociaciones ADD COLUMN IF NOT EXISTS dia_inicio      date;          -- día (España) del primer mensaje, para el tope chats_nuevos_dia
CREATE INDEX IF NOT EXISTS negociaciones_estado ON negociaciones (estado, actualizada_en);
CREATE INDEX IF NOT EXISTS negociaciones_anuncio ON negociaciones (anuncio_id);
CREATE INDEX IF NOT EXISTS negociaciones_dia ON negociaciones (dia_inicio);
