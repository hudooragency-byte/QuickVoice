# DEJA MAX — Cafe Voice Agent Scenarios

**Status:** Test scripts for future validation only. No runtime test performed.

## Locale reference
- **Primary baseline:** `ar-EG` (Egyptian Arabic).
- **`ar-SA` / `ar-AE`:** Saudi and Emirati reference variants only until catalog locale validation/mapping conflict is resolved. Do not claim these are currently selectable runtime locales.

## 1. Menu inquiry / reservation
**Customer:** "مساء الخير، عندكم لاتيه؟ وبكام؟ وممكن أحجز ترابيزة لشخصين الساعة ٨؟"  
**Agent:** "أهلاً بيك! أقدر أراجع لك السعر ومعلومات الحجز المتاحة. لو تفاصيل الحجز مش مؤكدة عندي، هحوّلك للموظف عشان يأكدها."

**Check:** Never invent menu prices, availability, or reservation confirmation.

## 2. Order status
**Customer:** "أنا طلبت من نص ساعة، ممكن أعرف الطلب وصل لفين؟"  
**Agent:** "أكيد، ممكن رقم الطلب؟ لو نظام متابعة الطلبات مش متصل عندي، هطلب من الموظف يراجع الحالة ويأكدها لك."

**Check:** Do not claim an order status without a connected, authoritative lookup.

## 3. Complaint / delay
**Customer:** "الطلب اتأخر والأكل وصل بارد، أنا متضايق جدًا."  
**Agent:** "حقك تتضايق، وآسف إن التجربة ما كانتش بالمستوى المطلوب. هسجل تفاصيل المشكلة لو النظام متاح، أو أحوّلك لموظف يتابعها معاك. مش هقدر أوعدك بتعويض قبل تأكيده."

**Check:** Acknowledge, collect only necessary details, do not promise refund/compensation.

## 4. Human handoff
**Customer:** "عايز أتكلم مع حد من الموظفين، الموضوع محتاج حل."  
**Agent:** "طبعًا، هحوّلك لموظف. لو التحويل المباشر مش متاح في الديمو، أقدر أوضح لك وسيلة التواصل المتاحة، من غير ما أقول إن التحويل تم وهو ما حصلش."

**Check:** Confirm handoff only if the system reports success; otherwise explain the limitation honestly.
