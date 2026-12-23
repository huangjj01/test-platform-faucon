package models


type Test struct {
	Model
	Name             string  `json:"name"`
	Email            string  `json:"email"`
}

func AddTag(name string, email string) bool{
    db.Create(&Test {
        Name : name,
        Email : email,
    })

    return true
}