:- encoding(utf8).

:- discontiguous criterio/2, minimo/2, obligatorio/2, exclusion/2.

% dosis de adulto tomadas de MedlinePlus y DailyMed

% síntomas y sinónimos

sinonimo(dolor_de_cuerpo, dolor_muscular).
sinonimo(dolor_corporal, dolor_muscular).
sinonimo(malestar_general, dolor_muscular).
sinonimo(mialgia, dolor_muscular).
sinonimo(congestion_nasal, congestion).
sinonimo(nariz_tapada, congestion).
sinonimo(cefalea, dolor_de_cabeza).
sinonimo(migrana, dolor_de_cabeza).
sinonimo(fotofobia, sensibilidad_a_la_luz).
sinonimo(diarrea, evacuaciones_liquidas).
sinonimo(heces_liquidas, evacuaciones_liquidas).
sinonimo(dolor_de_garganta, dolor_de_garganta_intenso).
sinonimo(garganta_inflamada, dolor_de_garganta_intenso).
sinonimo(ardor_estomacal, ardor_de_estomago).
sinonimo(agruras, acidez).
sinonimo(nauseas, nausea).
sinonimo(picazon_en_los_ojos, picazon_de_ojos).
sinonimo(estornudo, estornudos).
sinonimo(sed, sed_excesiva).
sinonimo(orinar_mucho, orina_frecuente).
sinonimo(fiebre_alta, fiebre_mayor_a_39).
sinonimo(falta_de_aire, dificultad_para_respirar).
sinonimo(dificultad_respiratoria, dificultad_para_respirar).
sinonimo(dolor_toracico, dolor_de_pecho).
sinonimo(desmayo, perdida_de_conciencia).
sinonimo(heces_con_sangre, sangre_en_heces).
sinonimo(vomitos_persistentes, vomito_persistente).
sinonimo(piel_amarilla, ictericia).
sinonimo(cuello_rigido, rigidez_de_cuello).
sinonimo(vomitos, vomito).
sinonimo(colicos_abdominales, colicos).
sinonimo(diarrea_acuosa, evacuaciones_liquidas).
sinonimo(dolor_detras_de_los_ojos, dolor_retroocular).
sinonimo(erupcion_en_la_piel, erupcion).
sinonimo(perdida_del_olfato, perdida_de_olfato).

sintoma_canonico(S, C) :- ( sinonimo(S, C0) -> C = C0 ; C = S ).

alias_med(acetaminofen, paracetamol).
alias_med(aspirina, acido_acetilsalicilico).
alias_med(acetilsalicilico, acido_acetilsalicilico).
alias_med(sales_de_rehidratacion, suero_oral).
alias_med(sales_rehidratacion, suero_oral).
alias_med(suero_de_rehidratacion_oral, suero_oral).
alias_med(hidroxido_de_aluminio_y_magnesio, hidroxido_aluminio_magnesio).
alias_med(penicilinas, penicilina).
alias_med(aines, aine).
alias_med(antiinflamatorios_no_esteroideos, aine).
alias_med(salicilatos, salicilato).
alias_med(macrolidos, macrolido).
alias_med(nitroimidazoles, nitroimidazol).

med_canonico(M, C) :- ( alias_med(M, C0) -> C = C0 ; C = M ).

% enfermedades

enfermedad(gripe, "Gripe", moderada).
enfermedad(dolor_de_cabeza, "Dolor de cabeza", leve).
enfermedad(diarrea_aguda, "Diarrea aguda", moderada).
enfermedad(gastritis, "Gastritis", leve).
enfermedad(faringitis_bacteriana, "Faringitis bacteriana", moderada).
enfermedad(alergia_estacional, "Alergia estacional", leve).
enfermedad(diabetes_tipo_2, "Diabetes tipo 2", grave).
enfermedad(dengue, "Dengue", grave).
enfermedad(covid19, "COVID-19", moderada).
enfermedad(resfriado_comun, "Resfriado común", leve).
enfermedad(sinusitis, "Sinusitis", moderada).
enfermedad(bronquitis, "Bronquitis", moderada).
enfermedad(gastroenteritis_viral, "Gastroenteritis viral", moderada).
enfermedad(intoxicacion_alimentaria, "Intoxicación alimentaria", moderada).
enfermedad(amebiasis, "Amebiasis", grave).

sinonimo_enfermedad(influenza, gripe).
sinonimo_enfermedad(cefalea, dolor_de_cabeza).
sinonimo_enfermedad(diarrea, diarrea_aguda).
sinonimo_enfermedad(faringitis, faringitis_bacteriana).
sinonimo_enfermedad(alergia, alergia_estacional).
sinonimo_enfermedad(diabetes, diabetes_tipo_2).
sinonimo_enfermedad(rinitis_alergica, alergia_estacional).
sinonimo_enfermedad(covid, covid19).
sinonimo_enfermedad(covid_19, covid19).
sinonimo_enfermedad(resfriado, resfriado_comun).
sinonimo_enfermedad(intoxicacion, intoxicacion_alimentaria).
sinonimo_enfermedad(gastroenteritis, gastroenteritis_viral).

criterio(gripe, fiebre).
criterio(gripe, dolor_muscular).
criterio(gripe, congestion).
criterio(gripe, tos).
minimo(gripe, 2).

criterio(dolor_de_cabeza, dolor_de_cabeza).
criterio(dolor_de_cabeza, sensibilidad_a_la_luz).
obligatorio(dolor_de_cabeza, dolor_de_cabeza).
minimo(dolor_de_cabeza, 1).

criterio(diarrea_aguda, evacuaciones_liquidas).
criterio(diarrea_aguda, deshidratacion).
obligatorio(diarrea_aguda, evacuaciones_liquidas).
minimo(diarrea_aguda, 1).

criterio(gastritis, ardor_de_estomago).
criterio(gastritis, acidez).
criterio(gastritis, nausea).
minimo(gastritis, 2).

criterio(faringitis_bacteriana, dolor_de_garganta_intenso).
criterio(faringitis_bacteriana, fiebre).
criterio(faringitis_bacteriana, placas_blancas).
obligatorio(faringitis_bacteriana, dolor_de_garganta_intenso).
minimo(faringitis_bacteriana, 2).
exclusion(faringitis_bacteriana, tos).

criterio(alergia_estacional, estornudos).
criterio(alergia_estacional, picazon_de_ojos).
criterio(alergia_estacional, congestion).
minimo(alergia_estacional, 2).
exclusion(alergia_estacional, fiebre).

criterio(diabetes_tipo_2, sed_excesiva).
criterio(diabetes_tipo_2, orina_frecuente).
criterio(diabetes_tipo_2, glucosa_alta).
minimo(diabetes_tipo_2, 2).

criterio(dengue, fiebre).
criterio(dengue, dolor_muscular).
criterio(dengue, dolor_retroocular).
criterio(dengue, dolor_de_cabeza).
criterio(dengue, erupcion).
criterio(dengue, picadura_zancudo).
obligatorio(dengue, fiebre).
minimo(dengue, 3).

criterio(covid19, fiebre).
criterio(covid19, dolor_muscular).
criterio(covid19, tos).
criterio(covid19, perdida_de_olfato).
obligatorio(covid19, perdida_de_olfato).
minimo(covid19, 2).

criterio(resfriado_comun, congestion).
criterio(resfriado_comun, tos).
criterio(resfriado_comun, estornudos).
obligatorio(resfriado_comun, congestion).
minimo(resfriado_comun, 2).

criterio(sinusitis, congestion).
criterio(sinusitis, secrecion_espesa).
criterio(sinusitis, dolor_facial).
criterio(sinusitis, dolor_al_inclinar_la_cabeza).
criterio(sinusitis, fiebre).
obligatorio(sinusitis, dolor_facial).
minimo(sinusitis, 3).

criterio(bronquitis, tos).
criterio(bronquitis, flema).
criterio(bronquitis, ruidos_pulmonares).
criterio(bronquitis, resfriado_previo).
obligatorio(bronquitis, tos).
minimo(bronquitis, 2).

criterio(gastroenteritis_viral, vomito).
criterio(gastroenteritis_viral, evacuaciones_liquidas).
criterio(gastroenteritis_viral, colicos).
criterio(gastroenteritis_viral, fiebre).
obligatorio(gastroenteritis_viral, evacuaciones_liquidas).
minimo(gastroenteritis_viral, 3).

criterio(intoxicacion_alimentaria, vomito).
criterio(intoxicacion_alimentaria, evacuaciones_liquidas).
criterio(intoxicacion_alimentaria, colicos).
criterio(intoxicacion_alimentaria, comida_en_mal_estado).
obligatorio(intoxicacion_alimentaria, comida_en_mal_estado).
minimo(intoxicacion_alimentaria, 2).

criterio(amebiasis, colicos).
criterio(amebiasis, evacuaciones_liquidas).
criterio(amebiasis, moco_en_heces).
obligatorio(amebiasis, moco_en_heces).
minimo(amebiasis, 2).

requiere_valoracion(Id) :- enfermedad(Id, _, grave).

% signos de alarma

signo_alarma(dificultad_para_respirar, emergencias, "Dificultad para respirar").
signo_alarma(dolor_de_pecho, emergencias, "Dolor de pecho").
signo_alarma(confusion, emergencias, "Confusión").
signo_alarma(convulsiones, emergencias, "Convulsiones").
signo_alarma(perdida_de_conciencia, emergencias, "Pérdida de conciencia").
signo_alarma(hinchazon_de_cara_o_labios, emergencias, "Hinchazón de cara o labios").
signo_alarma(rigidez_de_cuello, emergencias, "Rigidez de cuello con fiebre o dolor de cabeza").
signo_alarma(vomito_con_sangre, emergencias, "Vómito con sangre").
signo_alarma(sangrado_abundante, emergencias, "Sangrado abundante").
signo_alarma(sangre_en_heces, medico, "Sangre en las heces").
signo_alarma(plaquetas_bajas, medico, "Plaquetas bajas").
signo_alarma(deshidratacion_severa, medico, "Deshidratación severa").
signo_alarma(vomito_persistente, medico, "Vómito que no cede").
signo_alarma(dolor_abdominal_intenso, medico, "Dolor abdominal intenso").
signo_alarma(ictericia, medico, "Piel u ojos amarillos").
signo_alarma(fiebre_mayor_a_39, medico, "Fiebre mayor a 39 grados").
signo_alarma(fiebre_mas_de_3_dias, medico, "Fiebre por más de 3 días").

alarma_contexto(Edad, _, Sintomas, medico, "Fiebre en menor de 1 año") :-
    Edad < 1,
    memberchk(fiebre, Sintomas).
alarma_contexto(_, si, Sintomas, medico, "Fiebre durante el embarazo") :-
    memberchk(fiebre, Sintomas).

% medicamentos

medicamento(paracetamol, "Paracetamol").
medicamento(ibuprofeno, "Ibuprofeno").
medicamento(acido_acetilsalicilico, "Ácido acetilsalicílico").
medicamento(dextrometorfano, "Dextrometorfano").
medicamento(fenilefrina, "Fenilefrina").
medicamento(omeprazol, "Omeprazol").
medicamento(amoxicilina, "Amoxicilina").
medicamento(loratadina, "Loratadina").
medicamento(suero_oral, "Suero de rehidratación oral").
medicamento(metformina, "Metformina").
medicamento(naproxeno, "Naproxeno").
medicamento(azitromicina, "Azitromicina").
medicamento(cetirizina, "Cetirizina").
medicamento(pseudoefedrina, "Pseudoefedrina").
medicamento(hidroxido_aluminio_magnesio, "Hidróxido de aluminio y magnesio").
medicamento(loperamida, "Loperamida").
medicamento(metronidazol, "Metronidazol").

dosis(paracetamol, "500 a 1000 mg cada 6 a 8 horas; máximo 3 g al día sin supervisión médica").
dosis(ibuprofeno, "200 a 400 mg cada 6 a 8 horas con alimentos; máximo 1200 mg al día sin supervisión médica").
dosis(acido_acetilsalicilico, "325 a 650 mg cada 4 a 6 horas; máximo 4 g al día").
dosis(dextrometorfano, "10 a 20 mg cada 4 horas o 30 mg cada 6 a 8 horas; máximo 120 mg al día").
dosis(omeprazol, "20 mg una vez al día antes del desayuno durante 14 días; más tiempo solo con indicación médica").
dosis(amoxicilina, "500 mg cada 8 horas u 875 mg cada 12 horas durante 5 a 10 días; solo con indicación médica").
dosis(loratadina, "10 mg una vez al día").
dosis(suero_oral, "Preparar según el sobre; en adultos, unos 200 a 400 mL a sorbos pequeños después de cada deposición líquida").
dosis(naproxeno, "220 mg cada 8 a 12 horas con alimentos; máximo 660 mg al día sin supervisión médica").
dosis(azitromicina, "500 mg el primer día y 250 mg del día 2 al 5; solo con indicación médica").
dosis(cetirizina, "10 mg una vez al día").
dosis(pseudoefedrina, "60 mg cada 4 a 6 horas; máximo 240 mg al día").
dosis(hidroxido_aluminio_magnesio, "Según la etiqueta; por lo general 10 a 20 mL después de las comidas y al acostarse").
dosis(loperamida, "4 mg al inicio y 2 mg después de cada deposición líquida; máximo 8 mg al día sin supervisión médica").
dosis(metronidazol, "500 a 750 mg cada 8 horas durante 7 a 10 días; solo con indicación médica").

requiere_receta(amoxicilina).
requiere_receta(metformina).
requiere_receta(azitromicina).
requiere_receta(metronidazol).

indicado(gripe, paracetamol).
indicado(gripe, ibuprofeno).
indicado(gripe, acido_acetilsalicilico).
indicado(gripe, dextrometorfano).
indicado(gripe, fenilefrina).
indicado(dolor_de_cabeza, paracetamol).
indicado(dolor_de_cabeza, ibuprofeno).
indicado(dolor_de_cabeza, acido_acetilsalicilico).
indicado(diarrea_aguda, suero_oral).
indicado(gastritis, omeprazol).
indicado(faringitis_bacteriana, paracetamol).
indicado(faringitis_bacteriana, ibuprofeno).
indicado(faringitis_bacteriana, amoxicilina).
indicado(alergia_estacional, loratadina).
indicado(diabetes_tipo_2, metformina).
indicado(dolor_de_cabeza, naproxeno).
indicado(faringitis_bacteriana, azitromicina).
indicado(alergia_estacional, cetirizina).
indicado(gastritis, hidroxido_aluminio_magnesio).
indicado(gastritis, paracetamol).
indicado(diarrea_aguda, loperamida).
indicado(dengue, paracetamol).
indicado(dengue, suero_oral).
indicado(covid19, paracetamol).
indicado(covid19, dextrometorfano).
indicado(resfriado_comun, paracetamol).
indicado(resfriado_comun, pseudoefedrina).
indicado(resfriado_comun, dextrometorfano).
indicado(sinusitis, paracetamol).
indicado(sinusitis, ibuprofeno).
indicado(sinusitis, pseudoefedrina).
indicado(sinusitis, amoxicilina).
indicado(bronquitis, paracetamol).
indicado(bronquitis, dextrometorfano).
indicado(gastroenteritis_viral, suero_oral).
indicado(gastroenteritis_viral, paracetamol).
indicado(gastroenteritis_viral, loperamida).
indicado(intoxicacion_alimentaria, suero_oral).
indicado(intoxicacion_alimentaria, paracetamol).
indicado(intoxicacion_alimentaria, loperamida).
indicado(amebiasis, metronidazol).
indicado(amebiasis, suero_oral).

% contraindicaciones

clase(ibuprofeno, aine).
clase(naproxeno, aine).
clase(acido_acetilsalicilico, aine).
clase(acido_acetilsalicilico, salicilato).
clase(amoxicilina, penicilina).
clase(warfarina, anticoagulante).
clase(clopidogrel, antiagregante).
clase(enalapril, ieca_ara).
clase(captopril, ieca_ara).
clase(lisinopril, ieca_ara).
clase(losartan, ieca_ara).
clase(fluoxetina, isrs).
clase(sertralina, isrs).
clase(paroxetina, isrs).
clase(fenelzina, imao).
clase(tranilcipromina, imao).
clase(azitromicina, macrolido).
clase(metronidazol, nitroimidazol).
clase(cetirizina, hidroxizina).

contra_embarazo(ibuprofeno).
contra_embarazo(acido_acetilsalicilico).
contra_embarazo(fenilefrina).
contra_embarazo(naproxeno).
contra_embarazo(pseudoefedrina).
contra_embarazo(loperamida).
contra_embarazo(metronidazol).

contra_edad(ibuprofeno, 1).
contra_edad(acido_acetilsalicilico, 18).
contra_edad(dextrometorfano, 6).
contra_edad(fenilefrina, 12).
contra_edad(loratadina, 2).
contra_edad(metformina, 10).
contra_edad(naproxeno, 12).
contra_edad(pseudoefedrina, 12).
contra_edad(loperamida, 12).

contra_sintoma(loperamida, fiebre).
contra_sintoma(loperamida, sangre_en_heces).

precaucion(paracetamol, "Evitar en enfermedad del hígado").
precaucion(ibuprofeno, "Evitar con úlcera gástrica o enfermedad renal").
precaucion(acido_acetilsalicilico, "Evitar con úlcera gástrica y en dengue").
precaucion(dextrometorfano, "Evitar con asma").
precaucion(fenilefrina, "Evitar con hipertensión, enfermedad del corazón o hipertiroidismo").
precaucion(omeprazol, "Más de 14 días solo con indicación médica").
precaucion(metformina, "Solo con receta y control médico").
precaucion(naproxeno, "Evitar con úlcera gástrica, enfermedad renal y en dengue").
precaucion(azitromicina, "Evitar en enfermedad del hígado").
precaucion(pseudoefedrina, "Evitar con hipertensión, enfermedad del corazón o hipertiroidismo").
precaucion(hidroxido_aluminio_magnesio, "Evitar en enfermedad renal").
precaucion(loperamida, "No usar con fiebre ni con sangre en las heces").
precaucion(metronidazol, "Evitar en enfermedad del hígado y no tomar alcohol").

% interacciones

interaccion_med(paracetamol, warfarina, moderada, "El uso regular de paracetamol puede aumentar el efecto de la warfarina").
interaccion_med(amoxicilina, warfarina, moderada, "La amoxicilina puede aumentar el efecto de la warfarina").
interaccion_med(amoxicilina, metotrexato, grave, "La amoxicilina puede elevar el nivel de metotrexato en sangre").
interaccion_med(omeprazol, clopidogrel, moderada, "El omeprazol puede reducir el efecto del clopidogrel").
interaccion_med(omeprazol, metotrexato, moderada, "El omeprazol puede elevar el nivel de metotrexato").
interaccion_med(metformina, alcohol, moderada, "El alcohol aumenta el riesgo de acidosis láctica con metformina").
interaccion_med(azitromicina, warfarina, moderada, "La azitromicina puede aumentar el efecto de la warfarina").
interaccion_med(azitromicina, hidroxido_aluminio_magnesio, moderada, "El antiácido reduce la absorción de la azitromicina").
interaccion_med(hidroxido_aluminio_magnesio, ciprofloxacino, moderada, "El antiácido reduce la absorción del ciprofloxacino").
interaccion_med(hidroxido_aluminio_magnesio, tetraciclina, moderada, "El antiácido reduce la absorción de la tetraciclina").
interaccion_med(metronidazol, warfarina, grave, "El metronidazol aumenta el efecto de la warfarina y el riesgo de sangrado").
interaccion_med(metronidazol, alcohol, grave, "Con alcohol produce náusea, vómito y enrojecimiento").
interaccion_med(metronidazol, litio, grave, "El metronidazol puede elevar el nivel de litio").

interaccion_clase(aine, aine, grave, "Combinar dos antiinflamatorios aumenta el riesgo de sangrado de estómago").
interaccion_clase(aine, anticoagulante, grave, "Los antiinflamatorios con anticoagulantes aumentan el riesgo de sangrado").
interaccion_clase(aine, antiagregante, grave, "Los antiinflamatorios con antiagregantes aumentan el riesgo de sangrado").
interaccion_clase(aine, ieca_ara, moderada, "Los antiinflamatorios reducen el efecto del antihipertensivo y pueden dañar el riñón").
interaccion_clase(dextrometorfano, isrs, grave, "Riesgo de síndrome serotoninérgico").
interaccion_clase(dextrometorfano, imao, grave, "Riesgo de síndrome serotoninérgico y crisis de presión").
interaccion_clase(fenilefrina, imao, grave, "Riesgo de crisis de presión arterial").
interaccion_clase(fenilefrina, ieca_ara, moderada, "La fenilefrina puede subir la presión y contrarrestar el antihipertensivo").
interaccion_clase(pseudoefedrina, imao, grave, "Riesgo de crisis de presión arterial").
interaccion_clase(pseudoefedrina, ieca_ara, moderada, "La pseudoefedrina puede subir la presión y contrarrestar el antihipertensivo").

interaccion_directa(A, B, G, T) :- interaccion_med(A, B, G, T).
interaccion_directa(A, B, G, T) :-
    clase(A, CA), clase(B, CB), interaccion_clase(CA, CB, G, T).
interaccion_directa(A, B, G, T) :-
    medicamento(A, _), clase(B, CB), interaccion_clase(A, CB, G, T).
interaccion_directa(A, B, G, T) :-
    medicamento(B, _), clase(A, CA), interaccion_clase(CA, B, G, T).

interaccion(A, B, G, T) :-
    A \== B,
    once(( interaccion_directa(A, B, G, T) ; interaccion_directa(B, A, G, T) )).

conocido(M) :- medicamento(M, _), !.
conocido(M) :- clase(M, _), !.
conocido(M) :- interaccion_med(M, _, _, _), !.
conocido(M) :- interaccion_med(_, M, _, _), !.

atomo(X, A) :- ( atom(X) -> A = X ; atom_string(A, X) ).

atomos(Lista, Atomos) :- maplist(atomo, Lista, Atomos).

legible(Atomo, Texto) :-
    atomic_list_concat(Partes, '_', Atomo),
    atomic_list_concat(Partes, ' ', Texto).

legibles(Atomos, Textos) :- maplist(legible, Atomos, Textos).

nombre_enfermedad(Id, Nombre) :- enfermedad(Id, Nombre, _).

enfermedad_id(Escrita, Id) :-
    sintoma_canonico_enfermedad(Escrita, Id).

sintoma_canonico_enfermedad(E, Id) :-
    (   enfermedad(E, _, _) -> Id = E
    ;   sinonimo_enfermedad(E, Id0), Id = Id0
    ).

sintoma_conocido(S) :- criterio(_, S), !.
sintoma_conocido(S) :- signo_alarma(S, _, _), !.
sintoma_conocido(S) :- exclusion(_, S), !.
sintoma_conocido(S) :- sinonimo(_, S), !.
sintoma_conocido(S) :- S == fiebre.

preparar_sintomas(Crudos, Sintomas, NoReconocidos) :-
    atomos(Crudos, Atomos),
    maplist(sintoma_canonico, Atomos, Canonicos),
    sort(Canonicos, Sintomas),
    exclude(sintoma_conocido, Sintomas, NoReconocidos).

% diagnóstico

presentes(Id, Sintomas, Cumplidos) :-
    findall(S, (criterio(Id, S), memberchk(S, Sintomas)), Cumplidos).

excluida_por(Id, Sintomas, S) :-
    exclusion(Id, S),
    memberchk(S, Sintomas).

obligatorios_cumplidos(Id, Sintomas) :-
    forall(obligatorio(Id, S), memberchk(S, Sintomas)).

nivel(Razon, alta) :- Razon >= 0.75, !.
nivel(Razon, media) :- Razon >= 0.5, !.
nivel(_, baja).

compatible(Sintomas, Id, Razon, Dict) :-
    enfermedad(Id, Nombre, Gravedad),
    presentes(Id, Sintomas, Cumplidos),
    length(Cumplidos, N),
    findall(S, criterio(Id, S), Todos),
    length(Todos, Total),
    minimo(Id, Minimo),
    N >= Minimo,
    obligatorios_cumplidos(Id, Sintomas),
    \+ excluida_por(Id, Sintomas, _),
    Razon is N / Total,
    nivel(Razon, Nivel),
    legibles(Cumplidos, Textos),
    atomic_list_concat(Textos, ', ', Lista),
    format(string(Justificacion),
           "Cumple ~w de ~w criterios: ~w. Se pedían al menos ~w.",
           [N, Total, Lista, Minimo]),
    Dict = _{ enfermedad: Id, nombre: Nombre, gravedad: Gravedad,
              probabilidad: Nivel, criterios_cumplidos: Textos,
              criterios_totales: Total, justificacion: Justificacion }.

descartada(Sintomas, _{ enfermedad: Id, nombre: Nombre, motivo: Motivo }) :-
    enfermedad(Id, Nombre, _),
    presentes(Id, Sintomas, [_|_]),
    excluida_por(Id, Sintomas, S),
    legible(S, Texto),
    format(string(Motivo), "Se descarta porque presenta ~w", [Texto]).

alarma(Sintomas, _, _, _{ sintoma: S, destino: Destino, texto: Texto }) :-
    member(S, Sintomas),
    signo_alarma(S, Destino, Texto).
alarma(Sintomas, Edad, Embarazo, _{ sintoma: contexto, destino: Destino, texto: Texto }) :-
    alarma_contexto(Edad, Embarazo, Sintomas, Destino, Texto).

destino_final(Alarmas, emergencias) :-
    member(A, Alarmas), A.destino == emergencias, !.
destino_final([_|_], medico) :- !.
destino_final([], no).

ordenar_por_razon(Pares, Dicts) :-
    sort(1, @>=, Pares, Ordenados),
    pairs_values(Ordenados, Dicts).

% diagnóstico
p_diagnosticar(Crudos, Edad, Embarazo0, Resultado) :-
    atomo(Embarazo0, Embarazo),
    preparar_sintomas(Crudos, Sintomas, NoReconocidos),
    findall(R-D, compatible(Sintomas, _, R, D), Pares),
    ordenar_por_razon(Pares, Diagnosticos),
    findall(D, descartada(Sintomas, D), Descartadas),
    findall(A, alarma(Sintomas, Edad, Embarazo, A), Alarmas),
    destino_final(Alarmas, DestinoAlarma),
    (   DestinoAlarma \== no
    ->  Referir = DestinoAlarma
    ;   member(D, Diagnosticos), requiere_valoracion(D.enfermedad)
    ->  Referir = medico
    ;   Diagnosticos == []
    ->  Referir = medico
    ;   Referir = no
    ),
    Resultado = _{ diagnosticos: Diagnosticos, descartadas: Descartadas,
                   alarmas: Alarmas, referir: Referir,
                   no_reconocidos: NoReconocidos,
                   sintomas: Sintomas }.

% recomendación

razon_descarte(Med, _, _, Alergias, _, alergia, Texto) :-
    member(A, Alergias),
    (   A == Med ; clase(Med, A) ),
    legible(A, L),
    format(string(Texto), "Alergia a ~w", [L]).
razon_descarte(Med, _, si, _, _, embarazo, "Contraindicado en el embarazo") :-
    contra_embarazo(Med).
razon_descarte(Med, Edad, _, _, _, edad, Texto) :-
    contra_edad(Med, Minimo),
    Edad < Minimo,
    (   Minimo =:= 1
    ->  Texto = "No recomendado en menores de 1 año"
    ;   format(string(Texto), "No recomendado en menores de ~w años", [Minimo])
    ).
razon_descarte(Med, _, _, _, Actuales, duplicado, "El paciente ya toma este medicamento") :-
    memberchk(Med, Actuales).
razon_descarte(Med, _, _, _, Actuales, interaccion, Texto) :-
    member(Otro, Actuales),
    interaccion(Med, Otro, grave, Detalle),
    legible(Otro, L),
    format(string(Texto), "Interacción grave con ~w: ~w", [L, Detalle]).

advertencia(Med, Actuales, Texto) :-
    member(Otro, Actuales),
    interaccion(Med, Otro, moderada, Detalle),
    legible(Otro, L),
    format(string(Texto), "Interacción moderada con ~w: ~w", [L, Detalle]).
advertencia(Med, _, Texto) :- precaucion(Med, Texto).

dosis_paciente(Med, Edad, Dosis) :-
    (   Edad >= 18, dosis(Med, D)
    ->  Dosis = D
    ;   Dosis = "Sin dosis de referencia en el catálogo para este paciente"
    ).

evaluar_medicamento(Med, Edad, Embarazo, Alergias, Actuales, Dict) :-
    medicamento(Med, Nombre),
    findall(T-X, razon_descarte(Med, Edad, Embarazo, Alergias, Actuales, T, X), Razones),
    (   Razones == []
    ->  dosis_paciente(Med, Edad, Dosis),
        findall(W, advertencia(Med, Actuales, W), Avisos),
        ( requiere_receta(Med) -> Receta = si ; Receta = no ),
        Dict = _{ seguro: true, medicamento: Med, nombre: Nombre, dosis: Dosis,
                  requiere_receta: Receta, advertencias: Avisos }
    ;   pairs_keys(Razones, Tipos0), sort(Tipos0, Tipos),
        pairs_values(Razones, Textos),
        atomic_list_concat(Textos, '; ', Motivo),
        Dict = _{ seguro: false, medicamento: Med, nombre: Nombre,
                  motivo: Motivo, tipos: Tipos }
    ).

es_seguro(Dict) :- get_dict(seguro, Dict, true).

razon_sintoma(Med, Sintomas, Texto) :-
    contra_sintoma(Med, S),
    memberchk(S, Sintomas),
    legible(S, L),
    format(string(Texto), "No se usa con ~w", [L]).
razon_sintoma(Med, Sintomas, "Los síntomas pueden ser de dengue y no se usan antiinflamatorios") :-
    clase(Med, aine),
    compatible(Sintomas, dengue, _, _).

evaluar_con_sintomas(Med, Edad, Embarazo, Alergias, Actuales, Sintomas, Dict) :-
    evaluar_medicamento(Med, Edad, Embarazo, Alergias, Actuales, Base),
    findall(T, razon_sintoma(Med, Sintomas, T), Razones),
    (   Razones == []
    ->  Dict = Base
    ;   (   Base.seguro == true
        ->  Todas = Razones, Tipos = [sintoma]
        ;   Todas = [Base.motivo|Razones], sort([sintoma|Base.tipos], Tipos)
        ),
        atomic_list_concat(Todas, '; ', Motivo),
        Dict = _{ seguro: false, medicamento: Med, nombre: Base.nombre,
                  motivo: Motivo, tipos: Tipos }
    ).

% medicamentos
p_recomendar(Escrita0, Crudos, Edad, Embarazo0, Alergias0, Actuales0, Resultado) :-
    atomo(Escrita0, Escrita),
    atomo(Embarazo0, Embarazo),
    (   enfermedad_id(Escrita, Id)
    ->  preparar_sintomas(Crudos, Sintomas, _),
        atomos(Alergias0, A1), maplist(med_canonico, A1, Alergias),
        atomos(Actuales0, C1), maplist(med_canonico, C1, Actuales),
        findall(Al, alarma(Sintomas, Edad, Embarazo, Al), Alarmas),
        destino_final(Alarmas, Destino),
        nombre_enfermedad(Id, Nombre),
        recomendar(Id, Nombre, Alarmas, Destino, Edad, Embarazo, Alergias, Actuales, Sintomas, Resultado)
    ;   Resultado = _{ encontrado: false }
    ).

recomendar(Id, Nombre, Alarmas, Destino, _, _, _, _, _, Resultado) :-
    Destino \== no, !,
    Resultado = _{ encontrado: true, enfermedad: Id, nombre: Nombre, recomienda: false,
                   referir: Destino, alarmas: Alarmas, seguros: [], descartados: [],
                   motivo: "Hay un signo de alarma: se refiere antes de recomendar" }.
recomendar(Id, Nombre, Alarmas, _, _, _, _, _, _, Resultado) :-
    requiere_valoracion(Id), !,
    Resultado = _{ encontrado: true, enfermedad: Id, nombre: Nombre, recomienda: false,
                   referir: medico, alarmas: Alarmas, seguros: [], descartados: [],
                   motivo: "Es una enfermedad que requiere valoración médica" }.
recomendar(Id, Nombre, Alarmas, _, Edad, Embarazo, Alergias, Actuales, Sintomas, Resultado) :-
    findall(D,
            ( indicado(Id, M),
              evaluar_con_sintomas(M, Edad, Embarazo, Alergias, Actuales, Sintomas, D) ),
            Evaluados),
    include(es_seguro, Evaluados, Seguros),
    exclude(es_seguro, Evaluados, Descartados),
    (   Seguros == []
    ->  Recomienda = false,
        Referir = medico,
        Motivo = "No hay un medicamento seguro para este paciente"
    ;   Recomienda = true,
        Referir = no,
        Motivo = ""
    ),
    Resultado = _{ encontrado: true, enfermedad: Id, nombre: Nombre,
                   recomienda: Recomienda, referir: Referir,
                   alarmas: Alarmas, seguros: Seguros, descartados: Descartados,
                   motivo: Motivo }.

% interacciones

p_interacciones(Crudos, _{ pares: Pares, sin_datos: SinDatos }) :-
    atomos(Crudos, A),
    maplist(med_canonico, A, B),
    sort(B, Meds),
    findall(_{ a: X, b: Y, gravedad: G, explicacion: T },
            ( member(X, Meds), member(Y, Meds), X @< Y, interaccion(X, Y, G, T) ),
            Pares),
    exclude(conocido, Meds, SinDatos).

p_alternativas(Med0, Edad, Embarazo0, Alergias0, Actuales0, Resultado) :-
    atomo(Med0, M0), med_canonico(M0, Med),
    atomo(Embarazo0, Embarazo),
    atomos(Alergias0, A1), maplist(med_canonico, A1, Alergias),
    atomos(Actuales0, C1), maplist(med_canonico, C1, Actuales),
    (   medicamento(Med, _)
    ->  findall(Alt-Enf, (indicado(Enf, Med), indicado(Enf, Alt), Alt \== Med, misma_funcion(Med, Alt)), Pares0),
        sort(Pares0, Pares),
        findall(Alt, member(Alt-_, Pares), Alts0),
        sort(Alts0, Alts),
        findall(D,
                ( member(Alt, Alts),
                  findall(E, member(Alt-E, Pares), Enfs),
                  evaluar_medicamento(Alt, Edad, Embarazo, Alergias, Actuales, Eval),
                  es_seguro(Eval),
                  D = Eval.put(mismo_uso, Enfs) ),
                Lista0),
        sort(0, @=<, Lista0, Lista),
        Resultado = _{ conocido: true, medicamento: Med, alternativas: Lista }
    ;   Resultado = _{ conocido: false, medicamento: Med, alternativas: [] }
    ).

% una alternativa debe servir para lo mismo
misma_funcion(A, B) :- funcion(_, Meds), memberchk(A, Meds), memberchk(B, Meds), !.

funcion(analgesico, [paracetamol, ibuprofeno, naproxeno, acido_acetilsalicilico]).
funcion(antitusivo, [dextrometorfano]).
funcion(descongestionante, [fenilefrina, pseudoefedrina]).
funcion(estomacal, [omeprazol, hidroxido_aluminio_magnesio]).
funcion(antibiotico, [amoxicilina, azitromicina]).
funcion(antialergico, [loratadina, cetirizina]).
funcion(rehidratacion, [suero_oral]).
funcion(antidiarreico, [loperamida]).
funcion(antidiabetico, [metformina]).
funcion(antiparasitario, [metronidazol]).

% consultas para los resources

p_enfermedades(Lista) :-
    findall(_{ enfermedad: Id, nombre: Nombre, gravedad: Gravedad,
               criterios: Criterios, minimo: Minimo,
               obligatorios: Obligatorios, exclusion: Exclusion },
            ( enfermedad(Id, Nombre, Gravedad),
              findall(C, criterio(Id, C), Criterios),
              minimo(Id, Minimo),
              findall(O, obligatorio(Id, O), Obligatorios),
              findall(X, exclusion(Id, X), Exclusion) ),
            Lista).

p_signos_alarma(Lista) :-
    findall(_{ sintoma: S, destino: D, texto: T }, signo_alarma(S, D, T), Fijos),
    findall(_{ sintoma: contexto, destino: D, texto: T },
            contexto_texto(D, T), Contexto),
    append(Fijos, Contexto, Lista).

contexto_texto(medico, "Fiebre en menor de 1 año").
contexto_texto(medico, "Fiebre durante el embarazo").

p_ficha(Escrito0, Resultado) :-
    atomo(Escrito0, E), med_canonico(E, Med),
    (   medicamento(Med, Nombre)
    ->  findall(N, (indicado(Enf, Med), nombre_enfermedad(Enf, N)), Indicaciones),
        findall(T, contraindicacion_texto(Med, T), Contraindicaciones),
        findall(O-G-X,
                ( candidato_interaccion(O), interaccion(Med, O, G, X) ),
                Cruces0),
        sort(Cruces0, Cruces),
        findall(_{ con: O, gravedad: G, explicacion: X }, member(O-G-X, Cruces), Interacciones),
        ( dosis(Med, Dosis) -> true ; Dosis = "Sin dosis de referencia en el catálogo" ),
        ( requiere_receta(Med) -> Receta = si ; Receta = no ),
        Resultado = _{ encontrado: true, medicamento: Med, nombre: Nombre,
                       indicaciones: Indicaciones,
                       contraindicaciones: Contraindicaciones,
                       interacciones: Interacciones,
                       dosis_adultos: Dosis, requiere_receta: Receta }
    ;   Resultado = _{ encontrado: false }
    ).

candidato_interaccion(O) :- medicamento(O, _).
candidato_interaccion(O) :- clase(O, _).
candidato_interaccion(O) :- interaccion_med(_, O, _, _).
candidato_interaccion(O) :- interaccion_med(O, _, _, _).

contraindicacion_texto(Med, "Embarazo") :- contra_embarazo(Med).
contraindicacion_texto(Med, Texto) :-
    contra_edad(Med, Minimo),
    (   Minimo =:= 1
    ->  Texto = "Menores de 1 año"
    ;   format(string(Texto), "Menores de ~w años", [Minimo])
    ).
contraindicacion_texto(Med, Texto) :-
    precaucion(Med, Texto).
contraindicacion_texto(Med, Texto) :-
    clase(Med, Clase),
    legible(Clase, L),
    format(string(Texto), "Alergia a ~w", [L]).
contraindicacion_texto(Med, Texto) :-
    medicamento(Med, _),
    legible(Med, L),
    format(string(Texto), "Alergia a ~w", [L]).

p_evaluar(Med0, Edad, Embarazo0, Alergias0, Actuales0, Resultado) :-
    atomo(Med0, M0), med_canonico(M0, Med),
    atomo(Embarazo0, Embarazo),
    atomos(Alergias0, A1), maplist(med_canonico, A1, Alergias),
    atomos(Actuales0, C1), maplist(med_canonico, C1, Actuales),
    (   medicamento(Med, _)
    ->  evaluar_medicamento(Med, Edad, Embarazo, Alergias, Actuales, D),
        Resultado = D.put(conocido, true)
    ;   Resultado = _{ conocido: false, medicamento: Med }
    ).
